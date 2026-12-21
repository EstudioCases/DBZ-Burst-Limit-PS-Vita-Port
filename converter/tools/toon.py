"""Write 59 absolute LE offsets followed by one normalized U8 per vertex."""
import argparse
import csv
from pathlib import Path
import struct
import numpy as np
from mesh import read_nux
from cpk import Cpk
from pack_fighters import ACTORS
from posebank import HEADER, MAP

ROOT = Path(__file__).resolve().parents[1]
BANKS = 58

def require(test, filename):
    if not test:
        raise ValueError(f'Unexpected PAL bank: {filename}')

def alpha(cpk, data, actor, suffix):
    code = ACTORS[actor]
    name = f'form{actor}_{suffix}' if suffix else f'fighter{actor}'
    path = data/(name+'.bvg')
    with path.open('rb') as f:
        tag,nv,ni,nf,w,h,rw,rh = HEADER.unpack(f.read(HEADER.size))
        require(tag in (b'BVG3',b'BVG4') and (w,h)==(2048,2048)
                and 0<nv<=65535 and 0<ni<=524288 and ni%3==0, path)
        f.seek(HEADER.size+MAP.size+w*h+rw*rh*4)
        indices = np.frombuffer(f.read(ni*2),'<u2')
        require(len(indices)==ni and max(indices)<nv,path)
    models = read_nux(cpk.read(f'PAC/CMN/CH/{code}/{code}{suffix:03d}.NUX'))
    face, = [m for m in models[1:] if m.id==0]
    groups = models[0].groups + face.groups
    values = np.concatenate([g.colors[:,3] for g in groups])
    original = []
    start = 0
    for g in groups:
        original.append(g.triangles.astype(np.int32).ravel()+start)
        start += len(g.positions)
    original = np.concatenate(original)
    require(len(original)==ni and nv in (start,start+4), path)
    # FRZ002 and FRZ022 share this BC1 eye atlas split duplicates four corners. Recover the
    # actual source by index, then check every triangle including winding.
    origin = np.arange(nv)
    if nv>start:
        require(code=='BCFRZ' and suffix%10==2, path)
        for k in range(start,nv):
            src = np.unique(original[indices==k])
            require(len(src)==1,path)
            origin[k]=src[0]
    require(np.array_equal(original,origin[indices]),path)
    return values[origin].tobytes(),nv-start,ni

def export(cpk,table,data,path):
    with table.open('r',encoding='ascii',newline='') as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    require(len(rows)==BANKS,table)
    offsets=[(BANKS+1)*4]
    out=bytearray()
    total=0
    extra=0
    for k,row in enumerate(rows):
        actor,suffix=int(row['actor']),int(row['code'])
        require(k==int(row['model']) and ACTORS[actor]==row['name'],table)
        attr,added,count=alpha(cpk,data,actor,suffix)
        total+=count
        extra+=added
        out.extend(attr)
        offsets.append(offsets[0]+len(out))
        print(k,row['name'],suffix,len(attr),'duplicated',added,flush=True)
    require(extra==8,table)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(struct.pack(f'<{len(offsets)}I',*offsets)+out)
    require(path.stat().st_size==offsets[-1],path)
    print(f'{BANKS} banks, {total} indices checked, {len(out)} vertices '
          f'({extra} extra, {len(out)-out.count(255)} alpha != 255), {path.stat().st_size} bytes')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path)
    p.add_argument('--table',type=Path,default=ROOT/'tests/models.tsv')
    p.add_argument('--data',type=Path,default=ROOT/'build/data')
    p.add_argument('--out',type=Path,default=ROOT/'build/data/toon.bin')
    a=p.parse_args()
    export(Cpk(a.archive),a.table,a.data,a.out)
