"""FIN1, PAL BCCMN cameras and the four ultimate victim shots."""
from pathlib import Path
import struct, argparse, csv
from dataclasses import replace
import numpy as np
from cpk import Cpk
from animation import MotionBank, read_actions
from mesh import amb_records, read_skeleton
from drama_motion import track, camera
from pack_throws import clip_data, pack_m, rig_record, figures, check
from battle_lens import view_keys, angles
from shared_motion import camera_joints

ROOT=Path(__file__).resolve().parents[1]
AMC=(16,17,20,21,22,23,24)
HEADER=4*(2+25+4*(2+58+58+30))

def lens_data(view,lens):
    a=np.column_stack((view[:,:3].transpose(0,2,1).reshape(len(lens),12),lens)).astype('<f4')
    check(np.isfinite(a).all() and (a[:,13]>0).all(),'lens')
    check(np.max(np.abs(np.linalg.det(view[:,:3,:3])+1))<.00005,'camera basis')
    return a

def half(x):
    y=np.repeat(x,2,axis=0)
    y[1:-1:2]=.5*(x[:-1]+x[1:])
    return y

def clips(cmn):
    actions=read_actions(cmn,3)
    bank=MotionBank(cmn,11)
    for slot in range(1480,1484):
        action=actions[slot]
        check(action.bank==0 and action.motion==7371+(slot-1480) and not action.frame_limit,slot)
        check([(k.frame,k.words[0]) for k in action.events(4)]==[(0,0x3f000000)],slot)
        check(all(k.words[0]==2 or k.words[1]==0xffffffff for k in action.events(6)),slot)
        raw=bank.clip(action.motion)
        check(raw.frames==60 and 'XGOK_NCAMR' in raw.rotation_bones,slot)
        # Interpolate local translations and unwrapped binary turns before
        # composing matrices. Both the camera and body use the same clock.
        q=replace(raw,frames=120,angles=half(raw.angles),positions=half(raw.positions))
        check(np.array_equal(angles(q)[::2,3],angles(raw)[:,3]),'even angles')
        expr=np.zeros(120,np.uint8)
        for f,v in figures(action):expr[2*f:]=v
        check(set(expr)<={3,4} and expr[0]!=0,slot)
        yield q,expr

def rig_data(cpk,folder):
    with (folder/'tests/models.tsv').open('r',encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    check(len(rows)==58,'model table')
    with (folder/'build/data/throws.bmv').open('rb') as f:
        sig,_,count,n=struct.unpack('<4s3I',f.read(16))
        offsets=struct.unpack('<406I',f.read(58*28))
        check((sig,count,n)==(b'THR1',58,6),'run pack_throws.py first')
        for mid,row in enumerate(rows):
            check(int(row['model'])==mid and offsets[7*mid+1]>0,mid)
            code=row['name'];stem=code+row['code']
            rig=read_skeleton(cpk.read(f'PAC/CMN/CH/{code}/{stem}.AMB'))
            f.seek(offsets[7*mid])
            nb,nj=struct.unpack('<II',f.read(8))
            check(len(rig.names)==nb<=320 and 0<nj<=192,mid)
            f.seek(offsets[7*mid])
            record=f.read(20+64*nb+52*nj)
            used=np.frombuffer(record,dtype='<u4',offset=20+64*nb).reshape(nj,13)[:,0]
            check(max(used)<nb,mid)
            original,names=rig_record(rig,used,code[2:])
            check(record==original,('THR1 rig mismatch',stem))
            yield mid,stem,rig,used,names

def sample(rig,used,code,clip):
    def adapt(ch):return [x.replace('GOK_',code+'_',1) for x in ch]
    local=replace(clip,rotation_bones=adapt(clip.rotation_bones),translation_bones=adapt(clip.translation_bones))
    world=track(rig,used,local,world_only=True)
    points=world[:,camera_joints(rig)][:,:,:3,3].astype('f8')
    source,target=points[:,3],points[:,0]  # 24 NCAMR, 21 NCAMTARGET
    angle=angles(clip)[:,3]
    view,lens=view_keys(source,target,angle[:,0],angle[:,1])
    check(np.min(np.linalg.norm(source-target,axis=-1))>1.,code)
    return lens_data(view,lens),world

def audit(cpk,folder):
    from finish_gate import script,fighters
    from dialogue import calls
    pairs=records=0
    table=(folder/'vita/finish_gate.h').read_text('ascii')
    import re
    for actor in fighters:
        sp=None
        raw=cpk.read(f'PAC/CMN/CH/BC{actor}/BC{actor}M0.AMB')
        for k,_,b in amb_records(raw):
            if b[:4]==b'#BSK':
                check(not set(read_actions(bytes(b)))&{1480,1481,1482,1483},(actor,k))
                records+=1
            if k==2 and b[:4]==b'#SPX':sp=bytes(b)
        row=re.search(r'\{([\d,]+)\}, /\* '+actor+r' \*/',table)
        check(row is not None,actor)
        if not any(map(int,row.group(1).split(','))):continue
        check(sp is not None,actor)
        pos,start,n=struct.unpack_from('>III',sp,16)
        offsets=struct.unpack_from(f'>{n}I',sp,pos)
        s=sp[start:]
        def call(i):return int.from_bytes(s[i+2:i+6],'little')
        checked=0
        for program in range(60,86,5):
            if program>=n or not script(sp,program):continue
            base=call(offsets[program])
            a,b,c=(call(base+164+9*j) for j in range(3))
            beginning=list(calls(s,a,b))
            slots=[v[1] for _,op,v in beginning if op==0x88]
            ticks=sum(v[0] for _,op,v in beginning if op==0 and v)
            check(slots in ([16,17],[20,21],[22,23],[24]) and ticks==(240 if slots==[24] else 180),slots)
            for visit,(lo,hi) in enumerate(((b,c),(c,c+184))):
                ev=list(calls(s,lo,hi))
                check([v for _,op,v in ev if op==0x93]==[[0,1,1,21,1,24,120.]],actor)
                key=1480+visit+2*(actor=='RCM' and program==60)
                check([v for _,op,v in ev if op==0x1a]==[[1,8 if not visit else 0,key]],key)
            pairs+=1;checked+=1
        check(checked==2,actor)
    check(pairs==22,pairs)
    print('PAL:',records,'actor BSK tables, no overrides;',pairs,'SPX procedures, 44 victim shots')

def build(args):
    folder=args.base
    cpk=Cpk(args.cpk)
    if args.audit:audit(cpk,folder)
    out=args.out;out.parent.mkdir(parents=True,exist_ok=True)
    cmn=cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    bank=bytearray(HEADER)
    records={}
    def add(data):
        if data not in records:
            records[data]=len(bank)
            check(len(data)%4==0,'alignment')
            bank.extend(data)
        return records[data]
    refs=args.reference.open('wb') if args.reference else None
    amc=next(bytes(b)for k,fmt,b in amb_records(cmn)if b[:4]==b'#AMC' and k==0)
    shots=camera(amc,step=2)
    check(len(shots)==25,len(shots))
    offsets=[0]*25
    for i in AMC:
        v,l=shots[i]
        a=lens_data(v,l)
        a=np.vstack([a,a[-1]])
        check(len(a)==(240 if i==24 else 180),i)
        offsets[i]=add(a.tobytes())
        if refs:refs.write(a.tobytes())
        fov=np.rad2deg(2*np.arctan(1/l[:,1]))
        print('AMC',i,len(a),'ticks, FOV %.4f..%.4f'%(min(fov),max(fov)))
    moves=[]
    for q,expr in clips(cmn):
        mats,mapping=clip_data(q,'GOK')
        moves.append((q,expr,mapping,add(pack_m(mats)),[],[]))
    for model,stem,rig,used,names in rig_data(cpk,folder):
        for slot,(q,expr,mapping,ofs,maps,views) in enumerate(moves,1480):
            remap=np.array([mapping.get(name,0)for name in names],'<u4')
            maps.append(add(remap.tobytes()))
            a,world=sample(rig,used,stem[2:5],q)
            views.append(add(a.tobytes()))
            if refs:
                # Sparse matrices plus all 120 cameras for the x64 control.
                refs.write(struct.pack('<III',model,slot,len(used))+expr.tobytes()+a.tobytes())
                ident=world[[0,1,31,52,55,78,95,118,119]][:,used]@rig.inverse_bind[used]
                refs.write(pack_m(ident))
        if model%10==9:print('models',model+1,flush=True)
    if refs:refs.close()
    h=struct.pack('<4sI25I',b'FIN1',len(bank),*offsets)
    for clip,expr,mapping,ofs,maps,views in moves:
        h+=struct.pack('<118I',len(mapping),ofs,*maps,*views)+expr.tobytes()
        print('AMM',clip.index,len(mapping),'channels',len(set(maps)),'maps',len(set(views)),'cameras')
    check(len(h)==HEADER and len(bank)<0x800000,'FIN1 size')
    bank[:HEADER]=h
    if args.check:check(out.read_bytes()==bank,'FIN1 differs')
    else:out.write_bytes(bank)
    print('FIN1',len(bank),'bytes, 58 model rigs, 27840 camera/body ticks, 1320 establishing ticks')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--base',type=Path,default=ROOT)
    p.add_argument('--out',type=Path,default=ROOT/'build/data/finish.bmv')
    p.add_argument('--reference',type=Path)
    p.add_argument('--audit',action='store_true')
    p.add_argument('--check',action='store_true')
    build(p.parse_args())
