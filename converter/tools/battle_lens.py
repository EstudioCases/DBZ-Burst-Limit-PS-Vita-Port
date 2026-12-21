"""Compile original Versus SPX / DR_CMN and BSK camera tracks from the PAL CPK."""
from pathlib import Path
import os, argparse, csv, struct, math
from dataclasses import replace
from functools import lru_cache
os.environ['OPENBLAS_NUM_THREADS']='1'
from drama_motion import Cpk, np, ACTORS, amb_records, read_skeleton, MotionBank, track, camera
from dialogue import calls, shots
from shared_motion import CAMERA, effective_clips, camera_joints
from drama_shared import angles, screen
from animation import read_actions
from forms import FORMS, WARDROBE
ROOT=Path(__file__).resolve().parents[1]
def check(cond,reason):
    if not cond: raise ValueError(reason)
def identify(actor,form,slot,eye):
    check(0<=actor<32 and 0<=form<64 and slot<16384 and 22<=eye<=24,(actor,form,slot,eye))
    return (actor<<22)|(form<<16)|(slot<<2)|(eye-22)

def direct(pack):
    scenes=[];keys=[];lights=[];own=set();static=set()
    for phase,num in ((1,6),(201,15)):
        for i in range(1,num+1):
            name=f'V{i:02}_{phase:03}'
            data=pack.read(f'PAC/CMN/DR/{name}.AMB')
            sp=next(bytes(b)for _,_,b in amb_records(data) if bytes(b[:4])==b'#SPX')
            ticks,segments=shots(sp)
            wait=struct.unpack_from('<I',sp,42)[0]-102
            # The direct 0x1f1 keys are in a parallel SPX thread. Its clock
            # resets at each wait+102, separately from the director thread.
            t=0;lt=[]
            for ip,op,args in calls(sp,36,wait+36):
                if op==wait+102:t=0
                elif op==wait and args:t+=args[0]
                elif op==0x1f1:lt.append((t,*args,ip))
            poses=[[0,0],[0,0]]
            left,right=len(keys),len(lights)
            for s in segments:
                for q in s['commands']:
                    op,a=q['op'],q['args']
                    if op in (16,17):
                        check(q['at']==s['start'] and a[1]==0,(name,q))
                        if op==16:
                            check(a[2:4]==[0,0] and a[4] in (0,-25,25),a)
                            poses[a[0]][1]=int(a[4])
                        else:
                            check(a[2]in(0,180),a)
                            poses[a[0]][0]=1 if a[2]==0 else -1
                    if op==0x1f1:lt.append((q['at'],*a,q['offset']))
                check(not any(q['op']in(16,17,0x1f1) for q in s['conditional']),name)
                cam=s['camera']
                if len(cam)==3:
                    check(cam[0]==4,(name,cam))
                    eye,owner=cam[1],0
                    static.add(eye)
                    # Use a visible actor as the public selector even though
                    # the stage camera does not depend on either pose.
                    owner=s['clips'][0][0]
                    eye+=32
                else:
                    check(len(cam)==7 and cam[2]==cam[4] and cam[3]==21 and cam[5]in (22,23,24),(name,cam))
                    eye,owner=cam[5],cam[4]
                    for height in range(4):
                        active=[a for a in effective_clips(s,{0:height,1:height}) if a['args'][0]==owner]
                        check(len(active)==1 and active[0]['at']==s['start'],(name,active,owner))
                        own.add((active[0]['args'][2],eye))
                keys.append((s['start'],s['end'],eye,owner,poses[0][0] or 1,poses[0][1],poses[1][0] or 1,poses[1][1]))
            for tick,slot,x,y,z,ip in sorted(lt,key=lambda x:x[0]):
                length=math.hypot(x,y,z)
                check(.999<length<1.001 and slot in(0,1) and 0<=tick<ticks,(name,tick,slot,x,y,z))
                lights.append((tick,slot,x/length,y/length,z/length,ip))
            scenes.append((name,ticks,left,len(keys)-left,right,len(lights)-right))
    return scenes,keys,lights,own,static

def view_keys(eye,target,pitch,roll):
    # Vectorized equivalent of drama_shared.screen() at one sample per pose.
    f=target-eye
    f/=np.linalg.norm(f,axis=1,keepdims=True)
    r=np.cross(f,(0.,1.,0.))
    r/=np.linalg.norm(r,axis=1,keepdims=True)
    u=np.cross(r,f)
    cs,sn=np.cos(roll)[:,None],np.sin(roll)[:,None]
    axes=np.stack((cs*r+sn*u,cs*u-sn*r,f),axis=1)
    view=np.concatenate((axes,(-axes@eye[:,:,None])),axis=2)
    cot=1/np.tan(np.clip(pitch,np.radians(5.),np.radians(175.))*.5)
    lens=np.stack((cot*544/960,cot,-.08*f[:,0],-.004*f[:,1]),axis=1)
    for k in (0,len(view)//2,len(view)-1):
        m,j=screen(eye[k],target[k],pitch[k],roll[k])
        check(max(np.max(abs(m[:3]-view[k])),np.max(abs(j-lens[k])))<.00001,'camera basis mismatch')
    return view,lens

def look_frames(rig,code,clip):
    # Keep the original AMM translation delta relative to this AMO's bind.
    # Finger overlays in M1 are not on the NCAM->HEAD->WAIST hierarchy.
    def adapt(name):
        return ('X'+code if name[0]=='X' else code)+'_'+name.split('_',1)[1]
    converted=replace(clip,rotation_bones=list(map(adapt,clip.rotation_bones)),
                      translation_bones=list(map(adapt,clip.translation_bones)))
    points=track(rig,[],converted,world_only=True)[:,camera_joints(rig)][:,:,:3,3].astype('f8')
    canon=replace(clip,rotation_bones=['XGOK_'+s.split('_',1)[1] if s.startswith('X') else s for s in clip.rotation_bones])
    return points,angles(canon)
def masks(bank):
    for k,(n,f,o) in bank.entries.items():
        labels=[nm.split('_',1)[1] for j,nm in enumerate(bank.names)
                if 'NCAM' in nm and struct.unpack_from('>I',bank.buf,o+8*j)[0]]
        eyes=[j for j,n in enumerate(CAMERA,21) if j>=22 and n in labels]
        if 'NCAMTARGET' in labels and eyes:yield k,eyes

def build(pack,cache,folder):
    scenes,keys,lights,own,absolute=direct(pack)
    def character(code):
        path=cache/(code+'_!M0.amb' if code!='CMN' else 'CMN_!.amb') if cache else None
        if path and path.is_file():return path.read_bytes()
        file='BCCMN.AMB' if code=='CMN' else 'BC'+code+'M0.AMB'
        return pack.read(f'PAC/CMN/CH/BC{code}/{file}')
    cmn=character('CMN')
    dr=pack.read('PAC/CMN/DR/DR_CMN.AMB')
    bank=MotionBank(dr,1016)
    scripts=read_actions(cmn,4)
    common=MotionBank(cmn,11)
    actions=read_actions(cmn,3)
    cmasks=dict(masks(common))
    raw=next(bytes(v)for _,t,v in amb_records(dr)if t==5)
    ids=[k for k in range(struct.unpack_from('>I',raw,16)[0])if struct.unpack_from('>H',raw,32+8*k)[0]]
    amc=dict(zip(ids,camera(raw)))
    out=bytearray(); directory={}; seen={}; rows=[]
    def save(aid,form,slot,eye,motion,view,lens,source,note=''):
        frames=len(lens)
        check(frames>0 and frames<512,(slot,motion,frames))
        array=np.column_stack((view[:,:3].transpose(0,2,1).reshape(frames,12),lens)).astype('<f4')
        check(np.isfinite(array).all() and np.max(np.abs(np.linalg.det(view[:,:3,:3])+1))<.0005,(aid,form,slot,eye))
        b=array.tobytes()
        if b not in seen:
            seen[b]=len(out)//64
            out.extend(b)
        start=seen[b]
        check(start<1<<22,start)
        key=identify(aid,form,slot,eye)
        check(key not in directory,(aid,form,slot,eye))
        directory[key]=start|(frames<<22)
        rows.append((aid,form,slot,eye,source,motion,start,frames,note))
    for k in sorted(absolute):
        v,l=amc[k]
        save(31,63,k,22,k,v,l,'AMC')
    @lru_cache(maxsize=256)
    def shared(tag,motion):
        return (bank if tag==16 else common).clip(motion)
    for aid,actor in enumerate(ACTORS):
        code=actor[2:]; m0=character(code)
        acts={k:read_actions(bytes(b))for k,t,b in amb_records(m0)if b[:4]==b'#BSK'}
        local=MotionBank(m0,11 if code=='BRL' else 12)
        lmasks=dict(masks(local))
        for form in sorted([0]+[f for a,f in FORMS+WARDROBE if a==aid]):
            rig=read_skeleton(pack.read(f'PAC/CMN/CH/{actor}/{actor}{form:03}.AMB'))
            take={}; eyes={}
            for slot,eye in sorted(own):
                act=scripts[slot]
                check(act.bank==16,slot)
                take[slot]=act
                eyes.setdefault(slot,[]).append(eye)
            for slot,act in {**actions,**acts[4],**acts.get(4+(form%10),{})}.items():
                if act.bank==0 and act.motion in cmasks:e=cmasks[act.motion]
                elif act.bank==2 and act.motion in lmasks:e=lmasks[act.motion]
                else:continue
                take[slot]=act
                eyes[slot]=e
            used={}
            for slot,act in sorted(take.items()):
                codekey=act.bank,act.motion
                if codekey not in used:
                    clip=shared(*codekey) if act.bank in(0,16) else local.clip(act.motion)
                    used[codekey]=look_frames(rig,code,clip)
                points,rotation=used[codekey]
                for eye in eyes[slot]:
                    dest=points[:,0];src=points[:,eye-21]
                    note=','.join(f'{e.frame}:{e.words[1]}' for e in act.events(7) if e.words[0]==0 and 350<=e.words[1]<=551)
                    if np.min(np.linalg.norm(dest-src,axis=1))<.001:
                        check(act.bank!=16,(aid,form,slot,eye,'invalid VS eye'))
                        print('coincident',code,form,slot,eye)
                        continue
                    v,l=view_keys(src,dest,*rotation[:,eye-21].T)
                    save(aid,form,slot,eye,act.motion,v,l,act.bank,note)
        print(actor,len(out)//64,len(directory),flush=True)
    root=folder/'build/data'
    root.mkdir(exist_ok=True,parents=True)
    folder.joinpath('tests').mkdir(exist_ok=True,parents=True)
    folder.joinpath('vita').mkdir(exist_ok=True,parents=True)
    meta=struct.pack('<4s3I',b'BCL1',len(directory),len(out)//64,max(v>>22 for v in directory.values()))
    dest=root/'battle_lens.bin'
    with dest.open('wb')as f:
        f.write(meta)
        for k,v in sorted(directory.items()):f.write(struct.pack('<II',k,v))
        f.write(out)
    with (folder/'tests/battle_lens.tsv').open('w',newline='',encoding='ascii')as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow('actor form slot eye bank motion first samples camera_events'.split());w.writerows(rows)
    print(len(scenes),'scenes',len(keys),'shots',len(lights),'lights',len(rows),'refs',len(seen),'tracks',len(out)//64,'frames',dest.stat().st_size,'bytes')
    write_header(folder/'vita/battle_lens.h',meta,scenes,keys,lights)

def write_header(path,meta,scenes,keys,lights):
    _,n,frames,largest=struct.unpack('<4s3I',meta)
    F=lambda x:f'{x:.9f}f'
    with path.open('w',encoding='ascii',newline='\n')as h:
        def wr(line):print(line,file=h)
        wr("""/* Generated by tools/battle_lens.py from original PAL SPX, AMM and AMC.
   Store alongside impact_lens.h. All render functions consume a BLImpactLens. */
#ifndef BL_BATTLE_LENS_H
#define BL_BATTLE_LENS_H
#include "impact_lens.h"
#include <stdio.h>
#include <string.h>
#ifndef BL_BATTLE_LENS_FILE
#define BL_BATTLE_LENS_FILE "app0:data/battle_lens.bin"
#endif""")
        wr('enum { BL_CLIP_COUNT=%d, BL_CLIP_FRAMES=%d, BL_CLIP_MAX=%d };'%(n,frames,largest))
        wr("""typedef struct {unsigned short ticks,first,n,light,keys;} BLVsTrack;
typedef struct {unsigned short begin,end,eye,owner; signed char flip[2],z[2];} BLVsShot;
static const BLVsTrack blVsTracks[]={""")
        for name,*track in scenes:wr('    {%s}, /* %s */'%(','.join(map(str,track)),name))
        wr('};\nstatic const BLVsShot blVsShots[]={')
        for s,e,eye,who,l,z,r,w in keys:
            wr('    {%d,%d,%d,%d,{%d,%d},{%d,%d}},'%(s,e,eye,who,l,r,z,w))
        wr('};\nstatic const struct { unsigned short at,role; float v[3]; } blVsLights[]={')
        for t,who,x,y,z,_ in lights:wr('    {%d,%d,{%s,%s,%s}},'%(t,who,F(x),F(y),F(z)))
        wr("""};
static FILE *blClipFile;
static unsigned blClipDirectory[BL_CLIP_COUNT][2],blClipNext;
typedef struct { unsigned key,n; BLImpactLens v[BL_CLIP_MAX]; } BLCameraPage;
static BLCameraPage blClipPages[2];
static void bl_battle_lens_close(void){
    if(blClipFile)fclose(blClipFile);
    blClipFile=NULL;
    blClipPages[0].n=blClipPages[1].n=blClipNext=0;
}
static int bl_battle_lens_open(void){
    unsigned head[4],i;
    FILE *f;
    if(blClipFile)return 1;
    f=fopen(BL_BATTLE_LENS_FILE,"rb");
    if(!f)return 0;
    if(sizeof(BLImpactLens)!=64 || fread(head,1,16,f)!=16 || memcmp(head,"BCL1",4) ||
       head[1]!=BL_CLIP_COUNT || head[2]!=BL_CLIP_FRAMES || head[3]!=BL_CLIP_MAX ||
       fread(blClipDirectory,8,BL_CLIP_COUNT,f)!=BL_CLIP_COUNT || fseek(f,0,SEEK_END) ||
       ftell(f)!=16L+8L*BL_CLIP_COUNT+64L*BL_CLIP_FRAMES)goto fail;
    for(i=0;i<BL_CLIP_COUNT;i++){
        unsigned off=blClipDirectory[i][1],n=off>>22;
        if(!n || n>BL_CLIP_MAX || (off&0x3fffffu)>BL_CLIP_FRAMES-n ||
           (i && blClipDirectory[i][0]<=blClipDirectory[i-1][0]))goto fail;
    }
    blClipFile=f;
    return 1;
fail:
    fclose(f);
    return 0;
}
static BLCameraPage *bl_battle_page(unsigned key){
    unsigned lo=0,hi=BL_CLIP_COUNT,j,off,count;
    BLCameraPage *page;
    if(!blClipFile && !bl_battle_lens_open())return NULL;
    for(j=0;j<2;j++)if(blClipPages[j].n && blClipPages[j].key==key)return &blClipPages[j];
    while(lo<hi){
        unsigned mid=(lo+hi)>>1;
        if(blClipDirectory[mid][0]<key)lo=mid+1;else hi=mid;
    }
    if(lo==BL_CLIP_COUNT || blClipDirectory[lo][0]!=key)return NULL;
    off=blClipDirectory[lo][1];count=off>>22;
    page=&blClipPages[blClipNext++&1u];
    page->n=0;
    if(fseek(blClipFile,16L+8L*BL_CLIP_COUNT+64L*(off&0x3fffffu),SEEK_SET) ||
       fread(page->v,64,count,blClipFile)!=count)return NULL;
    page->key=key;
    page->n=count;
    return page;
}
/* actor = roster index. form = actual NUX code including costumes, not the bank index.
   recenter = XYZ subtracted from the APV1 palette. frame uses the same AMM clock as the palette. */
static int bl_battle_lens(unsigned actor,unsigned form,unsigned slot,unsigned frame,unsigned eye,const float *recenter,BLImpactLens *out){
    BLCameraPage *page;
    unsigned i;
    if(actor>=32 || form>=64 || slot>=16384 || eye<22 || eye>24 || !out)return 0;
    page=bl_battle_page((actor<<22)|(form<<16)|(slot<<2)|(eye-22));
    if(!page)return 0;
    *out=page->v[frame<page->n?frame:page->n-1];
    if(recenter)for(i=0;i<3;i++)
        out->view[i+9]+=out->view[i]*recenter[0]+out->view[i+3]*recenter[1]+out->view[i+6]*recenter[2];
    return 1;
}
/* BSK 7/0 activation windows for the APV1 actions. The caller tests
   opponent freeze at cue 550 and latches the eye through the cut. */
static unsigned bl_battle_eye(unsigned actor,unsigned form,unsigned slot,unsigned frame,int right){
    unsigned eye=right?24:22;
    if(slot==20 || slot==532)return frame<65?eye:0;
    if(slot>=460 && slot<=463)return 23;
    if(slot==1260 || slot==1772){
        unsigned first=((actor==10 && form%10==2)||(actor==12 && form%10==1))?7:
                       (slot==1260 && (actor==3 || actor==10))?2:3;
        return frame>=first?eye:0;
    }
    if(slot==1261 || slot==1773)return eye;
    if(slot==1262 || slot==1774)return frame<31?eye:0;
    return 0;
}
/* 82212598..822125D0, 821233A0. Use a presentation seed, not the combat RNG. */
static unsigned bl_battle_intro(unsigned *rng){
    *rng=(*rng*91u+37u)%2147483647u;
    return 1+*rng%6u;
}
static const BLVsTrack *bl_vs_track(int intro,unsigned scene){
    if(!scene || scene>(intro?6u:15u))return NULL;
    return &blVsTracks[(intro?0:6)+scene-1];
}
static const BLVsShot *bl_vs_shot(int intro,unsigned scene,unsigned tick){
    const BLVsTrack *track=bl_vs_track(intro,scene);
    unsigned i;
    if(track && tick<track->ticks)for(i=track->first;i<track->first+track->n;i++)
        if(tick<blVsShots[i].end && tick>=blVsShots[i].begin)return &blVsShots[i];
    return NULL;
}
static unsigned bl_vs_eye_owner(int intro,unsigned scene,unsigned tick){
    const BLVsShot *s=bl_vs_shot(intro,scene,tick);
    return s?s->owner:0;
}
/* actor, form, slot and frame belong to the camera owner. SPX 0x10/0x11
   place the camera carrier in world space. AMC shots are already absolute. */
static int bl_vs_lens(int intro,unsigned scene,unsigned tick,unsigned actor,unsigned form,unsigned slot,unsigned frame,BLImpactLens *out){
    const BLVsShot *s=bl_vs_shot(intro,scene,tick);
    unsigned i,role;
    if(!s)return 0;
    if(s->eye>=32)return bl_battle_lens(31,63,s->eye-32,(tick-s->begin)>>1,22,NULL,out);
    if(!bl_battle_lens(actor,form,slot,frame,s->eye,NULL,out))return 0;
    role=s->owner;
    for(i=0;i<3;i++){
        out->view[i]*=s->flip[role];
        out->view[6+i]*=s->flip[role];
        out->view[9+i]-=s->z[role]*out->view[6+i];
    }
    out->lens[2]=-.08f*out->view[2];
    return 1;
}
/* Pass the result of bl_vs_lens here once for each visible actor, then
   bl_impact_view() on the unmodified APV1 palette and render_cut_motion(). */
static int bl_vs_actor(int intro,unsigned scene,unsigned tick,unsigned role,const BLImpactLens *camera,BLImpactLens *out){
    const BLVsShot *s=bl_vs_shot(intro,scene,tick);
    unsigned i;
    if(!s || role>1 || !camera || !out)return 0;
    *out=*camera;
    for(i=0;i<3;i++){
        out->view[i+9]+=s->z[role]*out->view[i+6];
        out->view[i]*=s->flip[role];
        out->view[i+6]*=s->flip[role];
    }
    return 1;
}
/* SPX 0x1F1 is given in world coordinates. Return zero before the first
   override so the caller can keep the stage's normal lighting. */
static int bl_vs_light(int intro,unsigned scene,unsigned tick,unsigned role,const BLImpactLens *camera,float out[3]){
    const BLVsTrack *track=bl_vs_track(intro,scene);
    unsigned i,j;
    if(!track || !camera || !out || tick>=track->ticks)return 0;
    for(i=track->light+track->keys;i>track->light;){
        const float *d=blVsLights[--i].v;
        if(blVsLights[i].role!=role || blVsLights[i].at>tick)continue;
        for(j=0;j<3;j++)out[j]=d[0]*camera->view[j]+d[1]*camera->view[3+j]+d[2]*camera->view[6+j];
        return 1;
    }
    return 0;
}
/* bl_world_story(m) expects three rows of four and the lens. */
static void bl_vs_world(const BLImpactLens *camera,float m[16]){
    unsigned i,j;
    for(i=0;i<3;i++)for(j=0;j<4;j++)m[i*4+j]=camera->view[i+3*j];
    for(i=0;i<4;i++)m[12+i]=camera->lens[i];
}
#endif""")

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--out',type=Path,default=ROOT)
    args=parser.parse_args()
    build(Cpk(args.archive),args.cache,args.out)
