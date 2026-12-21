"""Compile the 0x1F1 per-actor world light keys from the PAL story scripts."""
from pathlib import Path
import math
import argparse
import struct
import os
import json
import functools
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
from drama_shared import (members,angles,screen,actor_transform,ACTORS,camera,
                          shared_bank,Cpk,amb_records,effective_clips)
from shared_motion import shared_world,camera_joints
from pack_fighters import read_skeleton

ROOT=Path(__file__).resolve().parents[1]


def require(ok,detail):
    if not ok: raise ValueError(detail)


def director(archive,raw,step=1):
    bank=shared_bank(archive)
    keys=[i for i in range(struct.unpack_from('>I',raw,16)[0])
          if struct.unpack_from('>H',raw,32+8*i)[0]]
    common=dict(zip(keys,camera(raw,step)))
    @functools.lru_cache(maxsize=32)
    def rig(code,form):
        prefix='BC'+code
        return read_skeleton(archive.read(f'PAC/CMN/CH/{prefix}/{prefix}{form:03}.AMB'))
    @functools.lru_cache(maxsize=96)
    def eyes(code,form,index):
        actor=rig(code,form)
        clip=bank.clip(index)
        ang=angles(clip)
        if step==2:
            ang=np.repeat(ang,2,axis=0)
            ang[1:-1:2]+=0.5*((ang[2::2]-ang[:-2:2]+np.pi)%(2*np.pi)-np.pi)
        return shared_world(actor,camera_joints(actor),clip,step==2)[:,:,:3,3],ang
    return common,eyes


def cast_table(image,scene,idx,mot):
    visible={int(c[0]) for s in scene['shots'] for c in s['clips']}
    visible.update(q['args'][0] for s in scene['shots'] for q in s['conditional'] if q['op']==26)
    cast={}
    classes={}
    require(struct.unpack_from('<4sI',mot,0)==(b'ZMV2',108),'ZMV2')
    pos,n,actors,stride=struct.unpack_from('<4I',mot,16+16*idx)
    require(pos and n==(scene['ticks']+1)//2 and 0<actors<=4,(idx,n,actors))
    for slot,code,form,cls in members(image,scene['episode'],visible):
        aid,suit,nv,nj=struct.unpack_from('<4I',mot,pos)
        require(aid==ACTORS.index('BC'+code) and form==suit,(idx,slot,code,form,aid,suit))
        pos+=16+48*nv
        cast[slot]=dict(code=code,form=form,i=len(cast),pose=None,p=np.zeros(3),yaw=0,T=np.eye(4))
        classes[slot]=cls
    require(len(cast)==actors and len(cast)==len(visible),(idx,visible))
    return cast,classes,np.frombuffer(mot,dtype='<u4',offset=pos,count=n)


def generate(archive,img,idx,key,scene,mot,common,eyes,local,views_out=None,mid=None):
    step=2 if mid is not None else 1
    cast,classes,positions=cast_table(img,scene,idx,mot)
    lights=np.zeros((len(cast),3))
    bank=np.zeros((len(positions),len(cast),3),dtype='<f4')
    records=[]
    camera_set=common
    if local:
        source=archive.read(f'PAC/CMN/DR/{key}.AMB')
        camera_set=camera(next(bytes(v)for _,kind,v in amb_records(source) if kind==5),step)
    lastcam=lastview=None
    previous=-1
    checked=0
    for ordinal,shot in enumerate(scene['shots']):
        if shot['camera']:lastcam=shot['camera']
        commands=[c for c in shot['commands'] if c['op'] in (16,17,0x1f1)]
        commands+=effective_clips(shot,classes)
        commands.sort(key=lambda c:c['at'])
        for c in commands:
            if c['op']!=0x1f1:continue
            slot,x,y,z=c['args']
            require(.999<math.hypot(x,y,z)<1.001 and slot in cast,(key,c))
            records.append((idx,c['at'],slot,cast[slot]['i'],c['offset'],x,y,z))
        require(not any(c['op']==0x1f1 for c in shot['conditional']),key)
        nxt=0
        def apply(c):
            args=c['args'];op=c['op'];slot=args[0]
            if slot not in cast:return
            a=cast[slot]
            if op==0x1f1:
                xyz=np.asarray(args[1:],dtype=np.float64)
                lights[a['i']]=xyz/np.linalg.norm(xyz)
            elif not local and op in (16,17):
                if op==16:a['p']=args[2:5]
                else:a['yaw']=args[2]
                a['T']=actor_transform(a['p'],a['yaw'])
            elif not local and op==26:
                clip=scene['motions'][str(args[2])]
                require(clip['bank']==16,(key,clip))
                a['pose']=eyes(a['code'],a['form'],clip['index'])
                a['since']=c['at'];a['loop']=bool(args[1]&8)
        f0=(shot['start']+1)//2
        f1=(shot['end']+1)//2
        for frame in range(f0,f1):
            require(previous+1==frame,(idx,ordinal,frame))
            previous=frame
            while nxt<len(commands) and commands[nxt]['at']<=2*frame:
                apply(commands[nxt]);nxt+=1
            half=None
            if local or (lastcam and lastcam[0]==4):
                k=ordinal if local and (not lastcam or lastcam[0]!=5) else lastcam[1]
                views,lenses=camera_set[k]
                t=min(len(views)-1,step*((2*frame-shot['start'])//2))
                lastview=views[t],lenses[t]
                if mid is not None:
                    at=min(t+1,len(views)-1)
                    half=views[at],lenses[at]
            elif lastcam and len(lastcam)>=7:
                dst,src=cast.get(lastcam[2]),cast.get(lastcam[4])
                if dst and src and src['pose'] is not None and dst['pose'] is not None:
                    def point(a,id,extra=0):
                        loc=id-21
                        sample=(2*frame-a['since'])//2
                        p,q=a['pose'];frames=len(p)
                        sample=sample*step+extra
                        t=sample%frames if a["loop"] else min(sample,frames-1)
                        return a['T'][:3,:3]@p[t,loc]+a['T'][:3,3],q[t,loc]
                    target,_=point(dst,lastcam[3])
                    eye,(pitch,roll)=point(src,lastcam[5])
                    if np.linalg.norm(eye-target)>.01:lastview=screen(eye,target,pitch,roll)
                    if mid is not None:
                        target,_=point(dst,lastcam[3],1)
                        eye,(pitch,roll)=point(src,lastcam[5],1)
                        if np.linalg.norm(eye-target)>.01:half=screen(eye,target,pitch,roll)
            if half is not None:
                mid[frame,:12]=half[0][:3,:].ravel()
                mid[frame,12:]=half[1]
            if lastview is not None:
                view,lens=lastview
                bank[frame]=lights@view[:3,:3].T
                if views_out is not None:
                    views_out[frame,:12]=view[:3,:].ravel()
                    views_out[frame,12:]=lens
                if frame in (f0,(f0+f1)//2,f1-1):
                    actual=np.frombuffer(mot,'<f4',count=4,offset=int(positions[frame]))
                    require(np.array_equal(np.asarray(lens,'<f4'),actual),(key,ordinal,frame,lens,actual))
                    checked+=1
        # A key on an odd final SPX tick takes effect at the next sample.
        for c in commands[nxt:]:
            if c['op']==0x1f1:apply(c)
    require(previous+1==len(bank) and np.isfinite(bank).all(),key)
    return bank,records,checked


HEADER=r'''
/* Called once per scene from the main thread. Free at story_release. */
#ifndef BL_SCENE_LIGHT_FILE
#ifdef NAT_ARM
#define BL_SCENE_LIGHT_FILE "app0:data/scene_light.bin"
#else
#define BL_SCENE_LIGHT_FILE "build/data/scene_light.bin"
#endif
#endif
static float *bl_scene_light_load(unsigned scene){
    const BLSceneLightRef *r;
    unsigned tag[2],bytes;
    FILE *f;
    float *out=NULL;
    if(scene>=108)return NULL;
    r=bl_scene_light_ref+scene;
    if(!r->offset)return NULL;
    f=fopen(BL_SCENE_LIGHT_FILE,"rb");
    if(!f)return NULL;
    bytes=12u*r->frames*r->cast;
    if(fread(tag,1,8,f)==8 && tag[0]==0x31544c53u && tag[1]==108 &&
       fseek(f,(long)r->offset,SEEK_SET)==0){
        out=(float*)malloc(bytes);
        if(out && fread(out,1,bytes,f)!=bytes){free(out);out=NULL;}
    }
    fclose(f);
    return out;
}
/* tick is the same 60 Hz clock as story_sample. castIndex is the index
 * in that MOT's cast, not the SPX slot and not the character number. */
static const float *bl_scene_light_at(const float *bank,unsigned scene,
                                      unsigned tick,unsigned castIndex){
    const BLSceneLightRef *r;
    const float *p;
    unsigned frame=tick/2;
    if(!bank||scene>=108)return NULL;
    r=bl_scene_light_ref+scene;
    if(!r->frames||castIndex>=r->cast)return NULL;
    if(frame>=r->frames)frame=r->frames-1;
    p=bank+3u*(frame*r->cast+castIndex);
    return (p[0]!=0.f||p[1]!=0.f||p[2]!=0.f)?p:NULL;
}
#endif
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--json',type=Path,default=ROOT/'tests/dialogue.json')
    p.add_argument('--data',type=Path,default=ROOT/'build/data')
    p.add_argument('--out',type=Path,default=ROOT/'build/data/scene_light.bin')
    p.add_argument('--header',type=Path,default=ROOT/'vita/scene_light.h')
    args=p.parse_args()
    img=None
    script=json.loads(args.json.read_text('utf8'))
    archive=Cpk(args.cpk)
    raw=next(bytes(b) for k,kind,b in amb_records(archive.read('PAC/CMN/DR/DR_CMN.AMB')) if kind==5)
    common,eyes=director(archive,raw)
    sources=[np.memmap(args.data/f,'u1',mode='r')for f in ('shared.mot','scenes.mot')]
    ref=[(0,0,0,0,0)]*108
    keys=[];checked=peak=0
    out=bytearray(struct.pack('<4sI',b'SLT1',108))
    seen=set()
    for name,d in script.items():
        scene=2*(d['episode']-1)+(d['phase']=='post')
        require(scene not in seen and 0<=scene<108,name)
        seen.add(scene)
        if not any(c['op']==0x1f1 for s in d['shots'] for k in ('commands','conditional') for c in s[k]):continue
        local=any(x['bank']!=16 for x in d['motions'].values())
        bank,k,checks=generate(archive,img,scene,name,d,sources[local],common,eyes,local)
        ref[scene]=(len(out),bank.shape[0],bank.shape[1],len(keys),len(k))
        keys.extend(k);out.extend(bank.tobytes());checked+=checks;peak=max(peak,bank.nbytes)
        print(name,scene,len(k),bank.shape,checks,flush=True)
    require(len(seen)==108 and len(keys)==520,(len(seen),len(keys)))
    lines=['/* PAL SPX 0x1F1. Sidecar axes match drama_v.cg and the MOT camera.',
           ' * Define BL_SCENE_LIGHT_KEYS to expose the raw world-space commands. */',
           '#ifndef BL_SCENE_LIGHT_H','#define BL_SCENE_LIGHT_H',
           '#include <stdio.h>','#include <stdlib.h>',
           'typedef struct {unsigned offset;unsigned short frames,cast,first,count;} BLSceneLightRef;',
           'static const BLSceneLightRef bl_scene_light_ref[108]={']
    lines+=['    {%u,%u,%u,%u,%u},'%r for r in ref]
    lines+=['};','#ifdef BL_SCENE_LIGHT_KEYS',
            'typedef struct {unsigned short scene,tick,slot,castIndex;unsigned offset;float world[3];} BLSceneLightKey;',
            'static const BLSceneLightKey bl_scene_light_key[520]={']
    lines+=['    {%u,%u,%u,%u,%u,{%.9ef,%.9ef,%.9ef}},'%r for r in keys]
    lines+=['};','#endif',HEADER]
    args.out.write_bytes(out)
    args.header.write_text('\n'.join(lines),encoding='ascii')
    print(f'{len(keys)} keys, {sum(bool(r[0]) for r in ref)} active scenes, {checked} bit-exact MOT lens checks, '
          f'{len(out)} bytes, max {peak} bytes resident')
if __name__=='__main__':main()
