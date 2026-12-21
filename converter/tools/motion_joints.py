"""Bake the 15 active physical PAL sphere centers for the existing AMV1 bank."""
import argparse
import csv
from pathlib import Path
import struct
import numpy as np
from cpk import Cpk
from drama_motion import mesh
from pack_fighters import MotionBank, read_actions
from body_joints import JOINTS

ROOT=Path(__file__).resolve().parents[1]


def require(ok,detail):
    if not ok:
        raise ValueError(detail)


def pic_arm(cpk,rig,matrices,moves,used,idx):
    # PIC_LARM1 is keyed but has no positive skin weights in Piccolo's mesh.
    # Recover its position from LCLAVICLE and each AMM local translation.
    # Rotation/scale of LARM1 itself do not move its own joint origin.
    parent=rig.parents[idx]
    require(rig.names[parent]=='PIC_LCLAVICLE' and parent in used,'PIC parent')
    raw=cpk.read('PAC/CMN/CH/BCPIC/BCPICM0.AMB')
    bank=MotionBank(raw,12)
    actions=read_actions(raw)
    hands=cpk.read('PAC/CMN/CH/BCPIC/BCPICM1.AMB')
    for ch in range(2):
        overlay=MotionBank(hands,ch)
        for key,entry in overlay.entries.items():
            if entry[0]:
                require(rig.names[idx] not in overlay.clip(key).translation_bones,'Unexpected hand translation')
    perm=np.searchsorted(used,parent)
    local=np.full((len(matrices),4),np.nan,dtype='<f4')
    local[:,3]=1
    for slot,air,first,pose,count,hits in moves:
        clip=bank.clip(actions[slot].motion)
        tr=np.broadcast_to(rig.translations[idx],(count,3)).copy()
        if rig.names[idx] in clip.translation_bones:
            tr+=clip.positions[:count,clip.translation_bones.index(rig.names[idx])]
        prev=local[pose:pose+count,:3]
        require(np.isnan(prev).all() or np.array_equal(prev,tr),'PIC pose alias')
        prev[:]=tr
    require(np.isfinite(local).all(),'PIC pose coverage')
    bind=local@rig.bind[parent].T
    return np.einsum('tki,tk->ti',matrices[:,perm],bind)


def convert(cpk,data,models,dest):
    with models.open(encoding='ascii',newline='') as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    require(len(rows)==58,'Model count')
    amv=data/'combos.amv'
    d=[]
    with amv.open('rb') as f:
        tag,n,*entry=struct.unpack('<4sI58I',f.read(240))
        require((tag,n)==(b'AMV1',58),'Expected combo_motion.py AMV1')
        entry.append(amv.stat().st_size)
        for i,r in enumerate(rows):
            f.seek(entry[i])
            index,nv,nj,nm,ns,np_=struct.unpack('<6I',f.read(24))
            require(int(r['model'])==i==index and 0<np_<=6000 and 0<nj<=192,i)
            f.seek(48*nv,1)
            moves=list(struct.iter_unpack('<HHIIHH',f.read(nm*16)))
            require(f.tell()+np_*nj*48+ns*20==entry[i+1],f'Palette boundary model {i}')
            d.append((f.tell(),nv,nj,np_,moves))
    dest.parent.mkdir(parents=True,exist_ok=True)
    offsets=[244]
    with dest.open('wb') as out:
        out.write(bytes(offsets[0]))
        for i,r in enumerate(rows):
            actor=r['name']
            start,nv,nj,nposes,moves=d[i]
            aid,rig,used,skin=mesh(cpk,actor[2:],int(r['code']),data)
            require((aid,len(used),len(skin))==(int(r['actor']),nj,nv),f'AMV model {i}')
            palette=np.memmap(amv,mode='r',dtype='<f4',offset=start,shape=(nposes,nj,4,3))
            centers=np.empty((nposes,15,2),dtype='<f4')
            slots=[rig.names.index(actor[2:]+'_'+s) for s in JOINTS]
            if actor=='BCPIC':
                require([j for j in slots if j not in used]==[slots[12]],'Changed Piccolo weights')
                fallback=pic_arm(cpk,rig,palette,moves,used,slots[12])
                slots[12]=rig.parents[slots[12]]
            lut=np.searchsorted(used,slots)
            require(np.array_equal(used[lut],slots),f'Absent joint in {i}')
            # Matrices are already translated to the ground and the waist,
            # held as four rows of three float32 values on Vita.
            for lo in range(0,nposes,128):
                hi=min(lo+128,nposes)
                xyz=np.einsum('tjki,jk->tji',palette[lo:hi,lut],rig.bind[slots,:,3])
                if actor=='BCPIC':
                    xyz[:,12]=fallback[lo:hi]
                require(np.isfinite(xyz).all() and np.abs(xyz[:,0,::2]).max()<.001,f'Bad center {i} {lo}')
                centers[lo:hi,:,0]=xyz[:,:,0]*np.float32(.365)+xyz[:,:,2]*np.float32(.931)
                centers[lo:hi,:,1]=xyz[:,:,1]
            centers.tofile(out)
            offsets.append(out.tell())
            del palette
            print(f'{i:2d} {actor} {r["code"]} {nposes} frames',flush=True)
        out.seek(0)
        out.write(struct.pack('<4sI59I',b'JNT1',58,*offsets))
    print(f'{len(rows)} models, {(offsets[-1]-244)//120} palettes, {dest.stat().st_size} bytes')


if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('cpk',type=Path)
    a.add_argument('--data',type=Path,default=ROOT/'build/data')
    a.add_argument('--models',type=Path,default=ROOT/'tests/models.tsv')
    a.add_argument('--out',type=Path,default=ROOT/'build/data/bl_motion_joints.bin')
    opt=a.parse_args()
    convert(Cpk(opt.cpk),opt.data,opt.models,opt.out)
