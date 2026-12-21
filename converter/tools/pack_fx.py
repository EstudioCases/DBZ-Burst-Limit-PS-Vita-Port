"""PAL combat particle textures. Repack original NTXR blocks in two GXM UBC3"""
from pathlib import Path
import struct
import argparse
import csv
import hashlib
from collections import defaultdict, Counter
import numpy as np
from cpk import Cpk
from pack_fighters import ACTORS
from ntxr import surfaces
from ubc_actor import morton
ROOT=Path(__file__).resolve().parents[1]
def require(ok,why):
    if not ok: raise ValueError(why)
def chunks(pack):
    for i,actor in enumerate(ACTORS):
        code=actor[2:]
        for bank,file in enumerate(('EAS'+code+'.NUT','ESP'+code+'.NUT','EHTMK3.NUT','ARST_'+code+'.NUX',code+'_MODEL.NUX')):
            if bank==2 and i:continue
            entry='PAC/CMN/CH/'+('BCCMN' if bank==2 else actor)+'/'+file
            tex=list(surfaces(pack.read(entry)))
            require(bool(tex),entry)
            yield i,bank,entry,tex

def ubc(t):
    require(t.width%4==0 and t.height%4==0,(t.width,t.height))
    raw=t.mips[0]
    if t.fmt==1:
        # Transparent 32x32 placeholders. BC2 alpha zero, BC3 alpha
        # endpoints and selector bits zero. RGB endpoints unchanged.
        require(t.width==t.height==32 and not np.frombuffer(raw,'u1').reshape(-1,16)[:,:8].any(),t.gid)
    else:require(t.fmt==2,t.gid)
    return raw

def layout(tiles,sheet):
    floor=np.zeros(512,dtype='i4')
    blocks=np.zeros((512,512,16),dtype='u1')
    uv={}
    for key in sorted(tiles,key=lambda v:(-v[1],-v[0])):
        w,h,_=key
        windows=np.lib.stride_tricks.sliding_window_view(floor,w//4)
        tops=windows.max(axis=1)
        x=int(tops.argmin());y=int(tops[x])
        require(y+h//4<=512,(w,h,x,y))
        floor[x:x+w//4]=y+h//4
        blocks[y:y+h//4,x:x+w//4]=np.frombuffer(tiles[key],'u1').reshape(h//4,w//4,16)
        uv[key]=(4*x,4*y,w,h,sheet)
    return uv,morton(blocks)

def verify(uv,raw,tiles):
    # Deinterleave by hand to validate both Morton axes and all source bytes.
    n=np.arange(512*512,dtype='u4')
    y=sum(((n>>(2*k))&1)<<k for k in range(9))
    x=sum(((n>>(2*k+1))&1)<<k for k in range(9))
    blocks=np.empty((512,512,16),dtype='u1')
    blocks[y,x]=np.frombuffer(raw,'u1').reshape(-1,16)
    for key,(a,b,w,h,sheet) in uv.items():
        tile=blocks[b//4:(b+h)//4,a//4:(a+w)//4]
        require(tile.tobytes()==tiles[key],(sheet,a,b,w,h))

FOOT=r"""
/* Actor order follows pack_fighters.ACTORS. bank: 0 EAS, 1 ESP,
   2 EHTMK3, 3 ARST, 4 MODEL. Index is the zero-based NTXR ordinal.
   For the common EHTMK3 bank any actor ID in [0,20] is valid. */
static const BLFxUV *bl_fx_uv(unsigned actor,unsigned bank,unsigned index){
    if(actor>=21 || bank>=5 || index>=bl_fx_span[actor][bank][1])return NULL;
    return bl_fx_uvs+bl_fx_span[actor][bank][0]+index;
}
#endif
"""
def run(cpk,out,header,report):
    records=[]
    tiles={}
    membership=defaultdict(set)
    refs=[[None]*5 for _ in ACTORS]
    for i,bank,entry,tex in chunks(Cpk(cpk)):
        refs[i][bank]=(len(records),len(tex))
        for n,t in enumerate(tex):
            raw=ubc(t)
            key=(t.width,t.height,hashlib.sha256(raw).digest())
            tiles[key]=raw
            membership[key].add(bank)
            records.append((i,bank,n,entry,t.gid,t.fmt,key))
    for ix in refs:ix[2]=refs[0][2]
    counts=Counter(r[-1] for r in records)
    alluv={}
    out.mkdir(parents=True,exist_ok=True)
    for sheet in range(2):
        subset={k:v for k,v in tiles.items() if int(membership[k]=={1} and counts[k]<10)==sheet}
        uv,raw=layout(subset,sheet)
        verify(uv,raw,subset)
        file=out/('fx%d.ubc'%sheet)
        file.write_bytes(raw)
        print(file,len(uv),'unique tiles',sum(map(len,subset.values())),'used bytes',len(raw),'bytes total')
        alluv.update(uv)
    require(len(records)<65536 and len(refs)==21,'count')
    header.parent.mkdir(parents=True,exist_ok=True)
    lines=['/* Extracted from the PAL NTXR effect banks by tools/pack_fx.py. */',
           '#ifndef BL_FX_UV_H','#define BL_FX_UV_H','#include <stddef.h>',
           'typedef struct { unsigned short x,y,w,h,sheet; } BLFxUV;',
           'static const unsigned short bl_fx_span[21][5][2]={']
    lines+=['    {'+','.join('{%d,%d}'%r for r in row)+'}, /* '+ac+' */' for row,ac in zip(refs,ACTORS)]
    lines+=['};','static const BLFxUV bl_fx_uvs[]={']
    report.parent.mkdir(parents=True,exist_ok=True)
    with report.open('w',encoding='ascii',newline='') as f:
        csvout=csv.writer(f,delimiter='\t',lineterminator='\n')
        csvout.writerow('actor bank index entry gid format x y width height sheet sha256'.split())
        for i,b,n,entry,gid,fmt,key in records:
            rect=alluv[key]
            csvout.writerow((i,b,n,entry,gid,fmt,*rect,key[2].hex()))
            lines.append('    {%d,%d,%d,%d,%d},'%rect)
    header.write_text('\n'.join([*lines,'};',FOOT]),encoding='ascii')
    print(len(records),'source surfaces, bank counts',dict(Counter(r[1] for r in records)))

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('cpk',type=Path)
    ap.add_argument('--out',type=Path,default=ROOT/'build/data')
    ap.add_argument('--header',type=Path,default=ROOT/'vita/fx_uv.h')
    ap.add_argument('--report',type=Path,default=ROOT/'tests/fx_uv.tsv')
    a=ap.parse_args()
    run(a.cpk,a.out,a.header,a.report)
