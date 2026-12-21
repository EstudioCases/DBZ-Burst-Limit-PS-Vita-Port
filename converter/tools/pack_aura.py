"""Read BAR/1 AME flame, line and release layers for all five PAL form slots."""
from pathlib import Path
import argparse
import csv
import struct
from mesh import amb_records
from cpk import Cpk
from pack_fighters import ACTORS
from ntxr import surfaces
ROOT=Path(__file__).resolve().parents[1]
CODES="GOK GHS GHM VGT KLL TRX PIC TSH YMC RAD NAP GNY RCM FRZ 16G 17G 18G CEL SBM BRL BDK".split()
PHASES=("idle","rise","charge","burst","release")
# AME blend offset depends on the PAL object type. 202 has two endpoint pairs.
BLEND={0x200:0x7c,0x201:0x7c,0x202:0x78,0x203:0x80}
def require(test,why):
    if not test:raise ValueError(why)
def child(buf,index):
    return bytes(list(amb_records(buf))[index][2])
def nodes(buf):
    magic,version,count,start=struct.unpack_from(">4sIII",buf)
    require((magic,version)==(b"#AME",0x20000),(magic,version))
    pending=[start]
    index={}
    while pending:
        pos=pending.pop()
        if not pos or pos in index:continue
        require(pos%16==0 and 64<=pos<=len(buf)-32,pos)
        _,k,fl,n,c,s,_=struct.unpack_from(">HHI12sIII",buf,pos)
        index[pos]=(k,n.partition(b"\0")[0],fl)
        pending.extend([s,c])
    require(len(index)+1==count,(len(index),count))
    offsets=sorted(index)
    for a,b in zip(offsets,offsets[1:]+[len(buf)]):
        yield (a,*index[a],buf[a:b])
def particle(k,buf):
    b=BLEND[k]
    mix,index=struct.unpack_from(">II",buf,b)
    colors=struct.unpack_from(">4I",buf,b-16) if k==0x202 else struct.unpack_from(">2I",buf,b-8)*2
    life,delay,*size=struct.unpack_from(">8f",buf,0x58 if k==0x203 else 0x48)
    total,n=struct.unpack_from(">fI",buf,b+32)
    require(n<512 and b+40+20*n<=len(buf),(n,b,len(buf)))
    frames=tuple(struct.unpack_from(">5f",buf,b+40+20*i) for i in range(n))
    return mix,index,colors,life,delay,size,total,frames
def node_tail(k,buf,bank,links):
    x,y,z,_,qx,qy,qz,qw=struct.unpack_from(">8f",buf,0x20)
    rot=struct.unpack_from(">3f",buf,0x68) if k in (0x200,0x201) else (0.,0.,0.)
    velocity=struct.unpack_from(">2f",buf,BLEND[k]+24)
    return ',%d,%s,%d,%d,%d,%s}'%(bank,','.join(map(literal,(x,y,z,qx,qy,qz,qw,*rot))),*links,','.join(map(literal,velocity)))
def literal(x):
    v=format(x,'.9g')
    return v+('.0f' if '.' not in v and 'e' not in v else 'f')
HEADER="""/* Extracted by tools/pack_aura.py from PAL BAR subbank 1. */
#ifndef BL_FX_AURA_H
#define BL_FX_AURA_H
#include <stddef.h>
typedef struct {float u0,v0,u1,v1,ticks;} BLFxFrame;
typedef struct {
    unsigned texture,blend,rgba0,rgba1,rgba2,rgba3,flags,kind;
    float life,delay,size[6];
    unsigned frames; float period;
    const BLFxFrame *uv;
    unsigned bank;
    float x,y,z,qx,qy,qz,qw,rot,rotRange,spin;
    unsigned short child,next,parent;
    float scrollU,scrollV;
} BLFxNode;
typedef struct {
    unsigned n;
    BLFxNode idle[2],rise[2],charge[2],burst[2],release[2];
} BLFxAura;
static const BLFxFrame bl_fx_frames[]={"""
FOOT="""};
/* actor is the lineup index, form is the state (not alternate costume). */
static const BLFxAura *bl_fx_aura_nodes(unsigned actor,unsigned form){
    return actor<21&&form<5 ? bl_fx_aura_bank+bl_fx_aura_lut[actor][form] : NULL;
}
/* tick is elapsed particle age, excluding delay. */
static const BLFxFrame *bl_fx_frame(const BLFxNode *p,unsigned tick){
    unsigned i;
    if(!p||!p->frames||p->period<1.f)return NULL;
    /* 821157bc..82115824 clears each UV timer and only wraps bit 16. */
    if(tick>=(unsigned)p->period){
        if(!(p->flags&0x10000u))return p->uv+p->frames-1;
        tick%=(unsigned)p->period;
    }
    for(i=0;i+1<p->frames;i++){
        unsigned span=(unsigned)p->uv[i].ticks;
        if((float)span<p->uv[i].ticks)span++;
        if(tick<span)break;
        tick-=span;
    }
    return p->uv+i;
}
#endif
"""
