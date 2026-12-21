"""Paletas PAL del atacante al volver a tierra en el plano 12 de BBCMN."""
from pathlib import Path
import argparse, csv, hashlib, os, struct
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
from cpk import Cpk
from pack_piece_movie import actor_library, MotionBank, read_actions

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'build/data/sky_pose214.bmv'

def build(cp):
    cm=cp.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    bank=MotionBank(cm,11)
    actions=read_actions(cm,3)
    # Estas dos pistas usan un fotograma por paso, sin las claves de
    # media velocidad de las animaciones 2048 a 2062 de BBCMN.
    for slot,n in ((973,17),(974,29)):
        action=actions[slot]
        assert action.motion==7369+slot-973 and bank.clip(action.motion).frames==n
        assert not list(action.events(4)) and not list(action.events(6))
    acquire,pose=actor_library(cp,ROOT,actions,False)
    data=bytearray(256)
    offsets=[]
    with (ROOT/'tests/models.tsv').open(encoding='ascii') as f:
        for i,row in enumerate(csv.DictReader(f,delimiter='\t')):
            assert i==int(row['model'])
            code,form=row['name'][2:],int(row['code'])
            nj=len(acquire(code,form)[2])
            offsets.append(len(data))
            for slot,n in ((973,17),(974,29)):
                m=pose(code,form,slot,bank)[0]
                assert m.shape==(n,nj,4,4) and 0<nj<=192 and np.isfinite(m).all()
                data.extend(m[:,:,:3,:].transpose(0,1,3,2).astype('<f4').tobytes())
            pose.cache_clear()
            acquire.cache_clear()
    assert len(offsets)==58
    struct.pack_into('<4s63I',data,0,b'SPV1',58,973,17,29,*offsets,len(data))
    return data

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--out',type=Path,default=OUT)
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    buf=build(Cpk(a.cpk))
    if a.check:
        assert buf==a.out.read_bytes()
    else:
        with a.out.open('xb') as f:
            f.write(buf)
    print('SPV1 models=58 slots=973,974 samples=%d bytes=%d sha256=%s'%(
          58*46,len(buf),hashlib.sha256(buf).hexdigest()))
