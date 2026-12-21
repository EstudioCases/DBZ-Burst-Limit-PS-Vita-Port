"""Bake the PAL lessons' passive stances and speech gestures into sparse BMV1."""
from pathlib import Path
import argparse, csv, hashlib, re, struct
from functools import lru_cache
from dataclasses import replace
import numpy as np
from cpk import Cpk
from animation import MotionBank, read_actions
from pack_basic import skeleton, source, packet, JOINTS
from compact_basic import compress
from finish_motion import half

BASE=Path(__file__).resolve().parents[1]
# Include both forms for the advanced course.
ROSTER=(0,2,5,12,13,21,51,56)

def bake(cp,root):
    from catalogue import lookup
    slots={71}|{row[2] for row in lookup('lessons') if row[2]}
    assert slots=={71,72,73,74,76}
    with (root/'tests/models.tsv').open('r',encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    cmn=cp.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    common=MotionBank(cmn,11)
    defaults=read_actions(cmn,3)
    read=lru_cache(None)(source)
    history=[]
    blob=bytearray(244)
    directory=[244]
    with (root/'build/data/combos.amv').open('rb') as amv:
        sig,n,*offsets=struct.unpack('<4s59I',amv.read(240))
        assert (sig,n)==(b'AMV1',58)
        for i,row in enumerate(rows):
            assert int(row['model'])==i
            if i in ROSTER:
                actor=row['name'];form=int(row['code'])
                stem=f'PAC/CMN/CH/{actor}/{actor}{form:03}'
                rig,used,bind=skeleton(cp,stem,i,amv,offsets)
                contacts=np.asarray([rig.names.index(actor[2:]+'_'+s)for s in JOINTS])
                profiles,body,hands=read(cp,actor)
                local={**profiles[4],**profiles.get(4+form%10,{})}
                count=0;entries=[];mats=[];centers=[]
                for key in sorted(slots):
                    action=local.get(key,defaults.get(key))
                    if action is None:continue
                    assert action.bank in (0,2)
                    clip=(body if action.bank==2 else common).clip(action.motion)
                    timing=[(e.frame,e.words[0]) for e in action.events(4)]
                    rate=1
                    if timing:
                        assert timing==[(0,0x3f000000)]
                        # At 0.5x, interpolate local Euler channels and positions
                        # before parenting. Preserve absolute pose keys in ticks.
                        rate=2
                        clip=replace(clip,frames=clip.frames*2,angles=half(clip.angles),positions=half(clip.positions))
                        action=replace(action,frame_limit=action.frame_limit*2,
                            tracks=tuple(replace(track,events=tuple(replace(e,frame=e.frame*2)
                              for e in track.events)) for track in action.tracks))
                    buf,j,_=packet(rig,used,bind,action,clip,hands,action.bank==0,contacts)
                    entries.append((key,action.motion,count,len(buf)))
                    count+=len(buf)
                    centers.append(j.tobytes());mats.append(buf)
                    history.append((i,actor,form,key,action.bank,action.motion,rate,len(buf),int(buf['expr'][0])))
                assert entries[0][0]==71
                blob.extend(struct.pack('<4I',i,len(used),len(entries),count))
                for cue in entries:blob.extend(struct.pack('<4I',*cue))
                blob.extend(b''.join(centers))
                p=np.concatenate(mats);p.dtype.names=('root','face','mat')
                limit=float(np.max(np.sum(np.abs(bind[0]),axis=1)))
                binary,errors=compress(p,len(used),i,'tutorial',limit)
                blob.extend(binary)
                print(i,actor,form,len(used),entries,'error_bound',errors[-1],flush=True)
            directory.append(len(blob))
    struct.pack_into('<4s60I',blob,0,b'BMV1',58,*directory)
    return blob,history

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('cpk',type=Path)
    cli.add_argument('--base',type=Path,default=BASE)
    cli.add_argument('--out',type=Path,default=BASE/'build/data/tutorial_pose.bmv')
    cli.add_argument('--report',type=Path,default=BASE/'tests/tutorial_pose.tsv')
    cli.add_argument('--check',action='store_true')
    ns=cli.parse_args()
    buf,rows=bake(Cpk(ns.cpk),ns.base)
    report='model\tactor\tform\tbsk\tbank\tamm\tticks_per_frame\tticks\tface0\n'+''.join('\t'.join(map(str,row))+'\n' for row in rows)
    if ns.check:
        assert buf==ns.out.read_bytes() and ns.report.read_text('ascii')==report
    else:
        ns.out.write_bytes(buf);ns.report.write_bytes(report.encode('ascii'))
    print('BMV1',len(buf),hashlib.sha256(buf).hexdigest())
if __name__=='__main__':main()
