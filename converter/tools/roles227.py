"""RLE1. Shared actions played by the victim after the SPX camera releases.
One set of local transforms per action, plus small maps to the 58 THR1 rigs.
"""
import argparse, csv, struct
from pathlib import Path
from dataclasses import replace
import numpy as np
from cpk import Cpk
from animation import MotionBank, read_actions
from combo_motion import layered, BODY_RECORD
from finish_motion import half, rig_data
from pack_throws import clip_data, pack_m, check

ROOT=Path(__file__).resolve().parents[1]
# Serialized order is shared with roles227.inc
JOBS=(('GOK',1490,35),('GOK',1491,60),('GNY',1305,160),('SBM',1372,40))

def source(cp,name,slot,frames):
    common=name=='GOK'
    stem='PAC/CMN/CH/BC'+name+'/BC'+name
    m0=cp.read('PAC/CMN/CH/BCCMN/BCCMN.AMB' if common else stem+'M0.AMB')
    bank=MotionBank(m0,11 if common else BODY_RECORD.get('BC'+name,12))
    act=read_actions(m0,3 if common else 4)[slot]
    q=bank.clip(act.motion)
    check(q.frames==frames and 'WAIST' in q.rotation_bones[0],(name,slot,q.frames,q.rotation_bones[:2]))
    if not common:
        m1=cp.read(stem+'M1.AMB')
        hands=[MotionBank(m1,i) for i in range(2)]
        q=layered(q,act,hands,frames)
    check([(e.frame,e.words[0]) for e in act.events(4)]==[(0,0x3f000000)],slot)
    q=replace(q,frames=frames*2,angles=half(q.angles),positions=half(q.positions))
    return q

def make(path):
    from combo_motion import ground
    from drama_motion import track
    cp=Cpk(path)
    buf=bytearray(8+4*4*(3+58))
    entries={}
    def add(blob):
        if blob not in entries:
            check(len(blob)%4==0,'unaligned blob')
            entries[blob]=len(buf)
            buf.extend(blob)
        return entries[blob]
    tracks=[]
    for name,slot,frames in JOBS:
        clip=source(cp,name,slot,frames)
        lut,axes=clip_data(clip,name)
        n=len(axes)
        print(name,slot,clip.frames,n,flush=True)
        tracks.append((clip,axes,[n,clip.frames,add(pack_m(lut))]))
    amv=(ROOT/'build/data/combos.amv').open('rb')
    offsets=struct.unpack('<4s59I',amv.read(240))[2:]
    for model,stem,rig,used,names in rig_data(cp,ROOT):
        amv.seek(offsets[model])
        h=struct.unpack('<6I',amv.read(24))
        skin=np.frombuffer(amv.read(48*h[1]),np.dtype([('pos','<3f'),('normal','<3f'),('w','<4f'),('j','<4H')]))
        bind=[np.ascontiguousarray(skin[k]) for k in ('pos','j','w')]
        for (src,slot,n),(clip,axes,row) in zip(JOBS,tracks):
            index=np.array([axes.get(name,0) for name in names],'<u4')
            check(len(index)<=320 and np.max(index&65535)<=row[0],(stem,clip.index))
            code=stem[2:5]
            def rename(lst):return [key.replace(src+'_',code+'_',1)for key in lst]
            local=replace(clip,rotation_bones=rename(clip.rotation_bones),
                          translation_bones=rename(clip.translation_bones))
            world=track(rig,used,local,world_only=True)
            mat=world[:,used]@rig.inverse_bind[used]
            low=ground(mat,*bind)
            check(np.all(np.isfinite(low)) and abs(low).max()<100,(model,slot))
            row.append(add(index.tobytes()+low.astype('<f4').tobytes()))
    amv.close()
    struct.pack_into('<4sI244I',buf,0,b'RLE1',len(buf),*(x for q,ax,row in tracks for x in row))
    return bytes(buf)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    out = ROOT / 'build/bank/roles227.amv'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(make(args.archive))
    print(out.name, out.stat().st_size, 'bytes')
