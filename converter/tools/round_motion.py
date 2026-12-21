"""Inter-round SPX 200. RND1 retains local channels plus per-model look cameras."""
from pathlib import Path
import argparse,struct,hashlib
import numpy as np
from finish_motion import (Cpk, MotionBank, read_actions, clip_data, pack_m, rig_data,
    camera_joints, angles, view_keys, lens_data, track, check, replace)
from mesh import amb_records
from dialogue import calls
ROOT=Path(__file__).resolve().parents[1]
HEADER=8+4*120*4
SAMPLES=(0,1,25,48,89,116,119)
def loop(a):
    # SPX bit 3 loops the action, at one AMM frame per two ticks.
    out=np.repeat(a,2,axis=0)
    out[1::2]=.5*(a+np.roll(a,-1,axis=0))
    return out
def camera23(rig,used,code,clip):
    def adapt(ch):return [x.replace('GOK_',code+'_',1) for x in ch]
    raw=replace(clip,rotation_bones=adapt(clip.rotation_bones),translation_bones=adapt(clip.translation_bones))
    world=track(rig,used,raw,world_only=True)
    points=world[:,camera_joints(rig)][:,:,:3,3].astype('f8')
    eye,target=points[:,2],points[:,0]
    a=angles(clip)[:,2]
    v,l=view_keys(eye,target,a[:,0],a[:,1])
    check(np.min(np.linalg.norm(eye-target,axis=-1))>1.,code)
    return lens_data(v,l),world
def audit(cpk,folder):
    import csv
    with (folder/'tests/models.tsv').open('r',encoding='utf-8-sig',newline='') as f:
        actors=sorted(set(r['name'] for r in csv.DictReader(f,delimiter='\t')))
    for actor in actors:
        data=cpk.read(f'PAC/CMN/CH/{actor}/{actor}M0.AMB')
        for k,_,b in amb_records(data):
            if b[:4]==b'#SPX' and k==2:sp=bytes(b)
            if b[:4]==b'#BSK':check(not set(read_actions(bytes(b)))&{460,461,462,463},(actor,k))
        p,o,n=struct.unpack_from('>3I',sp,16);s=sp[o:]
        check(n>200,actor)
        rec=struct.unpack_from('>I',sp,p+200*4)[0]
        st=int.from_bytes(s[rec+2:rec+6],'little')
        ops=list(calls(s,st,min(st+2700,len(s))))
        poses=[args for _,op,args in ops if op==26 and len(args)==3 and args[2] in range(460,464)]
        check(poses==[[j&1,8,bsk] for j,bsk in enumerate((462,463,463,462,460,463,462,461,463,460,461,462))],(actor,poses))
        cams=[args for _,op,args in ops if op==0x97]
        check(cams[:2]==[[j,0,j,21,j,23,60] for j in (0,1)],(actor,cams))
    print(len(actors),'M0 #SPX 200 procedures, common slots 460..463, point 23 to point 21')
def build(args):
    cpk=Cpk(args.cpk)
    out=args.out;out.parent.mkdir(parents=True,exist_ok=True)
    cmn=cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    actions=read_actions(cmn,3)
    common=MotionBank(cmn,11)
    buf=bytearray(HEADER); records={}
    def add(data):
        if data not in records:
            check(len(data)%4==0,'alignment')
            records[data]=len(buf);buf.extend(data)
        return records[data]
    moves=[]
    for slot in range(460,464):
        ac=actions[slot]
        check(ac.motion==7379+slot-460 and ac.bank==0 and not ac.frame_limit,slot)
        check([(k.frame,k.words[0]) for k in ac.events(4)]==[(0,0x3f000000)],slot)
        eyes=[e.words[1] for e in ac.events(6) if e.words[0]==2]
        check(eyes==([] if slot<462 else [5]),slot)
        src=common.clip(ac.motion)
        check(src.frames==(90 if slot<462 else 60),slot)
        q=replace(src,frames=2*src.frames,angles=loop(src.angles),positions=loop(src.positions))
        mats,mapping=clip_data(q,'GOK')
        moves.append((q,eyes[0] if eyes else 0,mapping,add(pack_m(mats)),[],[]))
    refs=args.reference.open('wb') if args.reference else None
    for model,stem,rig,used,names in rig_data(cpk,args.base):
        for slot,(q,expr,mapping,ofs,maps,views) in enumerate(moves,460):
            maps.append(add(np.array([mapping.get(name,0)for name in names],'<u4').tobytes()))
            a,world=camera23(rig,used,stem[2:5],q)
            views.append(add(a.tobytes()))
            if refs:
                refs.write(struct.pack('<III',model,slot,len(used))+a.tobytes())
                ident=world[list(SAMPLES)][:,used]@rig.inverse_bind[used]
                refs.write(pack_m(ident))
        if model%15==0:print('models',model+1,flush=True)
    if refs:refs.close()
    h=struct.pack('<4sI',b'RND1',len(buf))
    for clip,expr,mapping,ofs,maps,views in moves:
        h+=struct.pack('<120I',clip.frames,expr,len(mapping),ofs,*maps,*views)
        print('AMM',clip.index,len(mapping),'channels',len(set(maps)),'maps',len(set(views)),'cameras')
    check(len(h)==HEADER and len(buf)<0x800000,'RND1 size')
    buf[:HEADER]=h
    if args.check:check(out.read_bytes()==buf,'RND1 differs')
    else:out.write_bytes(buf)
    print('RND1',len(buf),'bytes',hashlib.sha256(buf).hexdigest())
    if args.audit:audit(cpk,args.base)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--base',type=Path,default=ROOT)
    p.add_argument('--out',type=Path,default=ROOT/'build/data/rounds.bmv')
    p.add_argument('--reference',type=Path)
    p.add_argument('--audit',action='store_true')
    p.add_argument('--check',action='store_true')
    build(p.parse_args())
