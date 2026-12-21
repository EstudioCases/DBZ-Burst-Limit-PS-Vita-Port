"""SPX selector 8: original per-stage AME, EFC.NUX geometry and EFC.NUT textures."""
import argparse,csv,json,math,re,struct
from collections import Counter
from pathlib import Path
import numpy as np
from mesh import read_nux
from pack_floor import Cpk,child,nodes,BLEND,surfaces,particle,node_tail,literal,positions,read,digest,ubc
from story import STAGES
from dialogue import entries
from scene_material import read_keys
from extra203 import vec

ROOT=Path(__file__).resolve().parents[1]

def common(src):
    # Reconstruct the correspondence from the installed bytes at the public UV addresses.
    hashes={};sheets=[positions((src/f'build/data/fx{k}.ubc').read_bytes())for k in range(2)]
    def remember(rect):
        x,y,w,h,s=rect
        if w and h:
            tag=digest(read(sheets[s],x,y,w,h).tobytes())
            hashes.setdefault((tag,w,h),rect)
            return tag
    text=(src/'vita/fx_floor.h').read_text('ascii').split('bl_floor_tiles[13]')[1]
    for row in text.splitlines()[1:14]:
        for rect in re.findall(r'\{(\d+),(\d+),(\d+),(\d+),(\d+)\}',row):
            remember(tuple(map(int,rect)))
    with (src/'tests/fx_uv.tsv').open('rt',encoding='ascii')as f:
        for r in csv.DictReader(f,delimiter='\t'):
            assert remember(tuple(int(r[k])for k in ('x','y','width','height','sheet')))==r['sha256']
    return hashes

def sheet(tiles,known):
    fresh=sorted((x for x in tiles if x not in known),key=lambda k:(-k[2],-k[1],k[0]))
    assert len(tiles)==55 and len(fresh)==7,(len(tiles),len(fresh))
    plane=np.zeros((128,128,16),'u1')
    x=y=mx=0
    for key in fresh:
        tag,w,h=key
        if x+w>512:x=0;y=mx
        assert y+h<=512
        plane[y//4:(y+h)//4,x//4:(x+w)//4]=np.frombuffer(tiles[key],'u1').reshape(h//4,w//4,16)
        known[key]=x,y,w,h,3
        x+=w;mx=max(mx,y+h)
    v=np.arange(128,dtype='u4')
    spread=sum(((v>>j)&1)<<(j*2)for j in range(7))
    tile=np.empty((128*128,16),'u1')
    tile[spread[:,None]|(spread[None,:]<<1)]=plane
    u=np.arange(128*128,dtype='u4')
    xx=sum(((u>>(j*2+1))&1)<<j for j in range(7))
    yy=sum(((u>>(j*2))&1)<<j for j in range(7))
    assert np.array_equal(tile,plane[yy,xx])
    for key in fresh:assert read(plane,*known[key][:4]).tobytes()==tiles[key]
    data=np.frombuffer(tile,'<u4')
    end=np.flatnonzero(data)[-1]+1
    words=['static const unsigned floor204Words[65536]={']
    words+= [','.join('0x%08xu'%x if x else '0' for x in data[i:min(i+16,end)])+',' for i in range(0,end,16)]
    return '\n'.join(words+['};',''])
