"""Palette-only PAL movement and reaction clips. Both streams are strict APV1."""
from pathlib import Path
import argparse, csv, struct, hashlib
from functools import lru_cache
from dataclasses import replace
from contextlib import ExitStack
import numpy as np
from cpk import Cpk
from animation import MotionBank,read_actions
from pack_poses import source,skeleton,dump
from combo_motion import layered,ground
from drama_motion import track
from body_joints import JOINTS
BASE=Path(__file__).resolve().parents[1]
def span(lo,hi):
    return set(range(lo,hi+1))
def bank_slots():
    base=span(0,19)|span(23,26)|{34,35}|span(96,115)|span(128,181)|span(192,206)|{210}|span(256,265)|span(270,290)|span(320,324)
    extra=span(50,57)|span(325,359)
    # 832+ are unrelated uses of the same slot number space.
    air={512+n for n in (base | span(50,57)) if n<320}
    # BSK 24 near-hit guard, ready state and their airborne counterparts.
    base |= span(360,379)|{390,392,396}
    air |= span(872,891)|{902}
    return (base,extra|air)

def packet(rig,used,bind,action,raw,hands,shared,contacts):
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
    waist=contacts[0]
    root=packets['root']
    root[:]=world[:,waist,:3,3]
    root[:,1]=ground(mat,*bind)
    mat[:,:,:3,3]-=root[:,None]
    for e in action.events(6):
        channel,index=e.words[:2]
        if channel==2:packets['expr'][e.frame:]=0 if index==0xffffffff else index
    packets['mat']=mat[:,:,:3].transpose(0,1,3,2)
    assert np.isfinite(mat).all() and np.isfinite(root).all()
    assert packets.itemsize==16+48*len(used)
    # Match motion_joints.py for all bones with a skin index. PIC_LARM1
    # is live in the source skeleton but has no positive blend weights.
    xyz=world[:,contacts][:,:,:3,3]-root[:,None]
    lookup=np.searchsorted(used,contacts)
    available=np.isin(contacts,used)
    assert available.all() or (np.nonzero(~available)[0].tolist()==[12] and rig.names[contacts[12]]=='PIC_LARM1')
    skin=np.einsum('tjki,jk->tji',packets['mat'][:,lookup[available]],rig.bind[contacts[available],:,3])
    assert np.max(abs(xyz[:,available]-skin))<.001
    xyz[:,available]=skin
    centers=np.empty((n,15,2),dtype='<f4')
    centers[:,:,0]=xyz[:,:,0]*np.float32(.365)+xyz[:,:,2]*np.float32(.931)
    centers[:,:,1]=xyz[:,:,1]
    assert np.isfinite(centers).all() and np.max(abs(centers[:,0,0]))<.001
    return packets,centers,xyz[:,:,(0,2)].astype("<f4")

def duration_header(path,history):
    path.parent.mkdir(parents=True,exist_ok=True)
    keys=sorted({r[5] for r in history})
    count={(r[0],r[5]):r[9] for r in history}
    banks={r[5]:r[3] for r in history}
    assert max(count.values())<=255 and max(keys)<1024
    with path.open('w',encoding='ascii') as fp:
        print('/* Source PAL #BSK/#AMM durations in ticks. 0 means no clip. */',file=fp)
        print('#ifndef BL_BASIC_FRAMES_H\n#define BL_BASIC_FRAMES_H',file=fp)
        print('static const unsigned short bl_basic_slot[]={'+','.join(map(str,keys))+'};',file=fp)
        print('static const unsigned char bl_basic_file[]={'+','.join(str(banks[k])for k in keys)+'};',file=fp)
        print('static const unsigned char bl_basic_duration[58][%d]={'%len(keys),file=fp)
        for i in range(58):
            print('  {'+','.join(str(count.get((i,k),0)) for k in keys)+'},',file=fp)
        print('};',file=fp)
        print("""static unsigned basic_frames(unsigned model,unsigned slot) {
    unsigned l=0,r=sizeof(bl_basic_slot)/sizeof(bl_basic_slot[0]);
    if(model>=58)return 0;
    while(l<r){
        unsigned i=(l+r)>>1;
        if(bl_basic_slot[i]==slot)return bl_basic_duration[model][i];
        if(bl_basic_slot[i]<slot)l=i+1;else r=i;
    }
    return 0;
}
#endif""",file=fp)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--base',type=Path,default=BASE)
    parser.add_argument('--out',type=Path,default=BASE/'build/data')
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    cpk=Cpk(args.archive)
    with (args.base/'tests/models.tsv').open('r',encoding='utf8') as fp:
        models=[(int(r['model']),r['name'],int(r['code'])) for r in csv.DictReader(fp,delimiter='\t')]
    assert len(models)==58
    cmn=cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    main_acts=read_actions(cmn,3)
    common=MotionBank(cmn,11)
    common.clip=lru_cache(None)(common.clip)
    sources=lru_cache(maxsize=3)(source)
    history=[]
    digests={}
    with ExitStack() as stack:
        amv=stack.enter_context((args.base/'build/data/combos.amv').open('rb'))
        tag,n,*offsets=struct.unpack('<4s59I',amv.read(240))
        assert tag==b'AMV1' and n==58
        banks=[]
        paths=['basic','basic_air']
        depths=[stack.enter_context((args.out/(name+'.xz')).open('wb')) for name in paths]
        for name in paths:
            out=stack.enter_context((args.out/(name+'.amv')).open('wb'))
            jt=stack.enter_context((args.out/(name+'.jnt')).open('wb'))
            root=stack.enter_context((args.out/(name+'.root')).open('wb'))
            out.write(struct.pack('<4sI',b'APV1',58)+bytes(58*4))
            jt.write(bytes(244));root.write(bytes(244))
            banks.append((out,jt,root,[],[244],[244]))
        for i,actor,form in models:
            stem=f'PAC/CMN/CH/{actor}/{actor}{form:03}'
            rig,used,bind=skeleton(cpk,stem,i,amv,offsets)
            contacts=np.asarray([rig.names.index(actor[2:]+'_'+s)for s in JOINTS])
            profiles,body,hands=sources(cpk,actor)
            profile=4+form%10
            local={**profiles[4],**profiles.get(profile,{})}
            info=[i,actor,form,len(used)]
            per_model={}
            for fi,keys in enumerate(bank_slots()):
                out,jt,rt,directory,jo,ro=banks[fi]
                assert len(directory)==i
                table={}
                for key in sorted(keys):
                    if key in local:
                        assert local[key].bank in (0,2),(actor,key,local[key])
                        table[key]=(local[key],body if local[key].bank==2 else common,profile if key in profiles.get(profile,{}) else 4)
                    elif key in main_acts:
                        assert main_acts[key].bank==0,(actor,key,main_acts[key])
                        table[key]=(main_acts[key],common,3)
                start=out.tell()
                directory.append(start)
                out.write(bytes(16+len(table)*16))
                frames=0;entries=[];reuse={}
                for key,(action,bank,profile_id) in table.items():
                    raw=bank.clip(action.motion)
                    h,j,space=packet(rig,used,bind,action,raw,hands,bank is common,contacts)
                    keybytes=h.tobytes()+j.tobytes()
                    sig=hashlib.sha256(keybytes).digest()
                    if sig not in reuse:
                        first,count=frames,len(h)
                        depths[fi].write(space.tobytes())
                        out.write(h.tobytes());jt.write(j.tobytes());rt.write(h['root'].tobytes())
                        reuse[sig]=(first,count,keybytes,space)
                        frames+=count
                    else:
                        first,count,check,sp=reuse[sig]
                        assert np.array_equal(sp,space)
                        assert check==keybytes
                    entries.append((key,action.motion,first,count))
                    alias=digests.setdefault(sig,(i,key))
                    xyz=h['root']
                    history.append((i,actor,form,fi,profile_id,key,action.bank,action.motion,first,count,*alias,*xyz[0],*xyz[-1],*(xyz.max(axis=0)-xyz.min(axis=0)),float(np.max(abs(h['mat'][0]-h['mat'][-1])))))
                jo.append(jt.tell());ro.append(rt.tell())
                assert jo[-1]-jo[-2]==frames*120 and ro[-1]-ro[-2]==frames*12
                end=out.tell()
                assert end==start+16+16*len(entries)+(16+len(used)*48)*frames
                out.seek(start)
                out.write(struct.pack('<4I',i,len(used),len(entries),frames))
                for e in entries:out.write(struct.pack('<4I',*e))
                out.seek(end)
                info.extend((len(entries),frames,end))
                del reuse
            print(*info,flush=True)
        for out,jt,rt,directory,jo,ro in banks:
            assert out.tell()<2**32,(out.name,out.tell())
            out.seek(8);out.write(struct.pack('<58I',*directory))
            jt.seek(0);jt.write(struct.pack('<4sI59I',b'JNT1',58,*jo))
            rt.seek(0);rt.write(struct.pack('<4sI59I',b'ROT1',58,*ro))
    dump(BASE/'tests/basic.tsv','model actor form file profile bsk bank amm first count alias_model alias_bsk x0 y0 z0 x1 y1 z1 range_x range_y range_z wrap_max',history)
    duration_header(BASE/'vita/basic_frames.h',history)

if __name__=='__main__':main()
