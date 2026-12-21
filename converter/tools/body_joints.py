"""Bake the 15 active PAL contact centers from the exact BLM1 pose palettes."""
import argparse
import csv
from pathlib import Path
import struct
import numpy as np
from cpk import Cpk
from pack_fighters import ACTORS, NFRAMES, read_skeleton

ROOT = Path(__file__).resolve().parents[1]
JOINTS = ('WAIST STOMACH NECK HEAD LLEG2 RLEG2 LFOOT RFOOT LARM2 RARM2 '
          'LHANDROT RHANDROT LARM1 RARM1 CHEST').split()
PAL_INDEX = tuple(range(12))+(16,17,18)


def joints(cpk, actor, code, blm):
    rig = read_skeleton(cpk.read(f'PAC/CMN/CH/{actor}/{actor}{code:03d}.AMB'))
    ids = [rig.names.index(actor[2:]+'_'+s) for s in JOINTS]
    with blm.open('rb') as f:
        magic, _, _, nf, nj = struct.unpack('<4sIIII',f.read(20))
        if magic!=b'BLM1' or nf!=NFRAMES or nj!=len(rig.bind):
            raise ValueError(f'Bad BLM1 palette in {blm}')
        f.seek(-nf*nj*48,2)
        mats = np.fromfile(f,dtype='<f4').reshape(nf,nj,3,4)
    # pack_fighters.build has already applied schedule(), local motions,
    # hand overlays and the exact per-frame lower vertex limit on Y. A
    # separate estimate of the floor would misalign these with BVG poses.
    pts = np.einsum('fjik,jk->fji',mats[:,ids],rig.bind[ids,:,3]).astype('<f4')
    if not np.isfinite(pts).all() or not np.array_equal(pts[0],pts[-1]):
        raise ValueError(f'Invalid joints or repeat frame in {blm}')
    if np.max(np.abs(pts[:,0,::2]))>0.001 or abs(pts).max()>512:
        raise ValueError(f'Centering error in {blm}')
    return pts


def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('cpk',type=Path)
    arg.add_argument('--models',type=Path,default=ROOT/'tests/models.tsv')
    arg.add_argument('--blm',type=Path,default=ROOT/'build/blm')
    arg.add_argument('--forms',type=Path,help='Separate BLM1 directory for variants')
    arg.add_argument('--out',type=Path,default=ROOT/'build/data/bl_body_joints.f32')
    opt=arg.parse_args()
    cpk=Cpk(opt.cpk)
    with opt.models.open(encoding='ascii',newline='') as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    if len(rows)!=58 or NFRAMES!=376:
        raise ValueError('Unexpected roster or pose bank')
    result=np.empty((len(rows),NFRAMES,len(JOINTS),3),dtype='<f4')
    names=set()
    for i,r in enumerate(rows):
        aid,actor,code=int(r['actor']),r['name'],int(r['code'])
        if i!=int(r['model']) or actor!=ACTORS[aid] or (i<21 and (aid!=i or code)):
            raise ValueError(f'Invalid model order {r}')
        name=f'form{aid}_{code}' if code else f'fighter{aid}'
        if name in names:
            raise ValueError(f'Duplicate model {name}')
        names.add(name)
        src=(opt.forms if code and opt.forms else opt.blm)/(name+'.blm')
        result[i]=joints(cpk,actor,code,src)
    opt.out.parent.mkdir(exist_ok=True,parents=True)
    result.tofile(opt.out)
    print(f'{len(names)} models, shape {result.shape}, {opt.out.stat().st_size} bytes, '
          f'peak horizontal waist residual {np.abs(result[:,:,0,::2]).max():.8g}')


if __name__=='__main__':
    main()
