"""Build APV1 from PAL Versus SPX, BSK and the character AMM banks."""
from catalogue import lookup
from pathlib import Path
import csv, struct, os, argparse
from dataclasses import replace
from functools import lru_cache

from dialogue import shots
from shared_motion import shared_bank, effective_clips, size_class
from cpk import Cpk
from animation import MotionBank,read_actions
from pack_fighters import BODY_RECORD
from mesh import amb_records, read_skeleton, read_nux, bind_face
from drama_motion import SKIN,track
from combo_motion import layered,ground
import numpy as np
PAL="GOK GHS GHM VGT KLL TRX PIC TSH YMC RAD NAP GNY RCM FRZ 16G 17G 18G CEL SBM BRL BDK".split()
BASE=Path(__file__).resolve().parents[1]
def scene_table(cpk):
    out=[]
    for phase,num in ((1,6),(201,15)):
        for i in range(1,num+1):
            name=f'V{i:02}_{phase:03}'
            data=cpk.read(f'PAC/CMN/DR/{name}.AMB')
            spx=next(bytes(b)for k,_,b in amb_records(data) if bytes(b[:4])==b'#SPX')
            ticks,segments=shots(spx)
            for s in segments:
                for size in range(4):
                    for q in effective_clips(s,{0:size,1:size}):
                        actor,flags,slot=q['args']
                        out.append((name,s['start'],s['end'],size,actor,q['at'],slot,flags,','.join(map(str,s['camera'])),q['offset']))
    return out
def dump(path,fields,rows):
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('w',newline='',encoding='utf8') as fp:
        c=csv.writer(fp,delimiter='\t',lineterminator='\n')
        c.writerow(fields.split())
        c.writerows(rows)
def schedule(cpk,folder):
    rows=scene_table(cpk)
    dump(folder/'tests/vs_poses.tsv','scene begin end height role tick bsk flags camera offset',rows)
    return rows

def header(path,rows,heights):
    groups={}
    for name,start,end,height,role,tick,key,flags,_,_ in rows:
        sc=int(name[1:3])-1+(6 if name.endswith('_201') else 0)
        assert tick==start and flags in (256,264) and role in (0,1)
        group=groups.setdefault((sc,height),{})
        pair=group.setdefault((start,end),[0,0,0,0])
        assert pair[role]==0
        pair[role]=key
        pair[role+2]=int(flags==264)
    lines=['/* PAL SPX from tools/pack_poses.py. Time is 60 Hz. Sample AMM at half speed. */',
           '#ifndef BL_VS_POSES_H','#define BL_VS_POSES_H',
           'typedef struct {unsigned short begin,end,bsk[2];unsigned char loop[2];} VsPose;',
           'static const unsigned char vs_model_size[58]={'+','.join(map(str,heights))+'};',
           'static const VsPose vs_pose_table[]={']
    ranges=[]
    n=0
    for sc in range(21):
        refs=[]
        for h in range(4):
            start=n
            expected=0
            for (a,b),vals in sorted(groups[sc,h].items()):
                assert a==expected and a<b
                expected=b
                lines.append('    {%d,%d,{%d,%d},{%d,%d}},'%(a,b,*vals))
                n+=1
            refs.append('{%d,%d}'%(start,n))
        ranges.append('    {'+','.join(refs)+'},')
    lines+=['};','static const unsigned short vs_pose_range[21][4][2]={',*ranges,'};',
    'static const VsPose *vs_pose(unsigned intro,unsigned scene,unsigned model0,unsigned tick){',
    '    const unsigned short *span; unsigned i;',
    '    if(!scene||scene>(intro?6u:15u)||model0>=58u)return 0;',
    '    span=vs_pose_range[scene-1u+(intro?0u:6u)][vs_model_size[model0]];',
    '    for(i=span[0];i<span[1];i++)if(tick<vs_pose_table[i].end)return vs_pose_table+i;',
    '    return 0;','}','#endif','']
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text('\n'.join(lines),encoding='ascii')

def skeleton(cpk,stem,i,amv,offsets):
    # The AMV has the authoritative bind-order, including tile seams from BVG.
    rig=read_skeleton(cpk.read(stem+'.AMB'))
    mesh=bind_face(read_nux(cpk.read(stem+'.NUX')),rig,0)
    used=np.unique(np.concatenate([m.bones[m.weights!=0] for m in mesh]))
    amv.seek(offsets[i])
    mid,nv,nj,_,_,_=struct.unpack('<6I',amv.read(24))
    assert mid==i and len(used)==nj and nj<=512
    skin=np.frombuffer(amv.read(nv*48),dtype=SKIN)
    assert np.array_equal(np.unique(skin['joints'][skin['weights']!=0]),np.arange(nj))
    # Check every packed vertex by bind position and joint labels. Extra
    # edge vertices in the atlas are duplicates of an authored vertex.
    xyz=np.concatenate([m.positions for m in mesh])
    joints=np.concatenate([m.bones for m in mesh])
    w=np.concatenate([m.weights for m in mesh])
    n=len(xyz)
    assert n<=nv and np.array_equal(xyz,skin['pos'][:n])
    assert np.array_equal(w,skin['weights'][:n])
    assert np.array_equal(joints[w!=0],used[skin['joints'][:n][w!=0]])
    for tup in skin[n:]:assert np.any(tup==skin[:n])
    return rig,used,tuple(np.ascontiguousarray(skin[k]) for k in ('pos','joints','weights'))

def source(cpk,actor):
    stem=f'PAC/CMN/CH/{actor}/{actor}'
    local=cpk.read(stem+'M0.AMB')
    hands=cpk.read(stem+'M1.AMB')
    body=MotionBank(local,BODY_RECORD.get(actor,12))
    hands=[MotionBank(hands,i) for i in range(2)]
    profiles={i:read_actions(bytes(v)) for i,_,v in amb_records(local) if bytes(v[:4])==b'#BSK'}
    return profiles,body,hands

def frame_packet(rig,used,bind,action,raw,hands,shared,drama):
    n=min(raw.frames,action.frame_limit or raw.frames)
    assert n>0
    if shared:
        code=next(x[:3]for x in rig.names if x.endswith('_WAIST'))
        def names(s):return [x.replace('GOK_',code+'_',1) for x in s]
        raw=replace(raw,rotation_bones=names(raw.rotation_bones),translation_bones=names(raw.translation_bones))
    body=layered(raw,action,hands,n)
    world=track(rig,used,body,world_only=True)
    mat=world[:,used]@rig.inverse_bind[used]
    packets=np.zeros(n,dtype=[('root','<f4',3),('expr','<u4'),('mat','<f4',(len(used),4,3))])
    if not drama:
        waist=next(i for i,x in enumerate(rig.names) if x.endswith('_WAIST'))
        root=packets['root']
        root[:]=world[:,waist,:3,3]
        root[:,1]=ground(mat,*bind)
        mat[:,:,:3,3]-=root[:,None]
    for e in action.events(6):
        channel,index=e.words[:2]
        if channel==2:packets['expr'][e.frame:]=0 if index==0xffffffff else index
    packets['mat']=mat[:,:,:3].transpose(0,1,3,2)
    assert np.isfinite(mat).all() and np.isfinite(packets['root']).all()
    assert packets.itemsize==16+48*len(used)
    return packets


def eligible(image,actor,height,rows):
    winners=set(lookup('victory_poses')[actor])
    used=set()
    for scene,_,_,size,role,_,slot,*_ in rows:
        if role and scene.endswith('_001'):
            # Both players can be either role; the size test uses role zero.
            used.add(slot)
        elif not role and size==height and (scene.endswith('_001') or scene in winners):
            used.add(slot)
    return used

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--base',type=Path,default=BASE)
    parser.add_argument('--out',type=Path,default=BASE/'build/data/poses.amv')
    args=parser.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    cpk=Cpk(args.archive)
    image=None
    with (args.base/'tests/models.tsv').open('r',encoding='utf8') as fp:
        models=[(int(r['model']),r['name'],int(r['code'])) for r in csv.DictReader(fp,delimiter='\t')]
    assert len(models)==58
    heights=[size_class(image,PAL.index(a[2:]),form%10) for i,a,form in models]
    rows=schedule(cpk,BASE)
    header(BASE/'vita/vs_poses.h',rows,heights)
    cmn=cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    main_acts=read_actions(cmn,3)
    drama_acts=read_actions(cmn,4)
    common=MotionBank(cmn,11)
    dr=shared_bank(cpk)
    dr.clip=lru_cache(None)(dr.clip)
    sources=lru_cache(maxsize=3)(source)
    history=[]
    with (args.base/'build/data/combos.amv').open('rb') as amv,args.out.open('wb') as out:
        tag,n,*offsets=struct.unpack('<4s59I',amv.read(240))
        assert tag==b'AMV1' and n==58
        out.write(struct.pack('<4sI',b'APV1',58)+bytes(58*4))
        directory=[]
        for i,actor,form in models:
            assert len(directory)==i
            code=actor[2:]
            stem=f'PAC/CMN/CH/{actor}/{actor}{form:03}'
            rig,used,bind=skeleton(cpk,stem,i,amv,offsets)
            profiles,body,hands=sources(cpk,actor)
            profile=4+form%10
            local={**profiles[4],**profiles.get(profile,{})}
            table={key:(main_acts[key],common,3)for key in (20,532)}
            for key in (40,41,552,553,1260,1261,1262,1772,1773,1774):
                if key in local:
                    assert local[key].bank==2
                    table[key]=(local[key],body,profile if key in profiles.get(profile,{}) else 4)
            for key in eligible(image,PAL.index(code),heights[i],rows):
                assert drama_acts[key].bank==16
                table[key]=(drama_acts[key],dr,4)
            start=out.tell()
            directory.append(start)
            out.write(bytes(16+len(table)*16))
            frames=0;entries=[];reuse={}
            for key,(action,bank,profile_id) in sorted(table.items()):
                sig=(action.bank,action.motion,action.frame_limit,tuple((e.frame,*e.words[:2]) for e in action.events(6)))
                if sig not in reuse:
                    raw=bank.clip(action.motion)
                    frameset=frame_packet(rig,used,bind,action,raw,hands,bank is not body,bank is dr)
                    pose_count=len(frameset)
                    out.write(frameset.tobytes())
                    reuse[sig]=(frames,pose_count)
                    frames+=pose_count
                first,count=reuse[sig]
                entries.append((key,action.motion,first,count))
                history.append((i,actor,form,heights[i],profile_id,key,action.bank,action.motion,first,count))
            end=out.tell()
            assert end==start+16+16*len(entries)+(16+len(used)*48)*frames
            out.seek(start)
            out.write(struct.pack('<4I',i,len(used),len(entries),frames))
            for e in entries:out.write(struct.pack('<4I',*e))
            out.seek(end)
            print(i,actor,form,len(used),len(entries),frames,end,flush=True)
        assert end<2**31
        out.seek(8);out.write(struct.pack('<58I',*directory))
    dump(BASE/'tests/poses.tsv','model actor form height profile bsk bank amm first count',history)
if __name__=='__main__':main()
