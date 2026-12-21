"""Convert original PAL UIMIN_TOP and UIMIN_CR{1..3} assets to GXM."""
from pathlib import Path
import struct
import numpy as np
from front import LANG
from front_motion import pack
from portraits import morton
from ui import Cpk,load_ui,Track
from dataclasses import replace
from copy import copy

class MenuTrack(Track):
    """Cyclic Catmull-Rom. The last PAL key joins the first one.
    AMA's mode 2 uses the two adjacent knots as tangents. Mode 1's
    acceleration would otherwise flatten the first arc and hold the last."""
    def sample(self,frame):
        if self.kind==1 and self.loop and self.frames==240 and self.times==(0,60,120,180) and self.modes==(2,2,2,2):
            i,offset=divmod(frame%240,60)
            t=offset/60.
            out=list(self.values[i])
            for j in range(3):
                p,x,y,q=(self.values[k%4][j] for k in (i-1,i,i+1,i+2))
                out[j]=x+.5*t*(y-p+t*(2*p-5*x+4*y-q+t*(3*(x-y)+q-p)))
            return tuple(out)
        return super().sample(frame)

def menu_layout(layout):
    layout=copy(layout)
    layout.actions=list(layout.actions)
    for i,act in enumerate(layout.actions):
        p=act.position
        if p is not None and p.loop and p.frames==240:
            layout.actions[i]=replace(act,position=MenuTrack(p.kind,p.frames,p.loop,p.times,p.modes,p.values))
    return layout

COMMON=[(1024,1024),(1024,512),(512,512)]
LANGPAGE=[(512,512)]
TEXT={0,1,2,8,9,10,17,18,19,26,27,28,35,36,37,44,45,46,53,54,55}
META=1048576

def packpages(pages,arts,base):
    items=[(p.width//4+2,p.height//4+2,k) for k,p in arts.items()]
    for m in range(4):
        for e in range(4):
            n,order=pack(items,pages,m,e)
            if n==len(items):break
        else:continue
        break
    else:raise ValueError(('packing',pages,len(arts)))
    dest=[np.zeros((h,w,16),np.uint8) for w,h in pages]
    pos={}
    for bw,bh,key,x,y,i in order:
        p=arts[key]
        assert p.fmt==2
        w,h=bw-2,bh-2
        raw=np.frombuffer(p.mips[0],np.uint8,count=w*h*16).reshape(h,w,16)
        dest[i][y:y+bh,x:x+bw]=np.pad(raw,((1,1),(1,1),(0,0)),mode='edge')
        # A duplicated edge texel also has to repeat the BC3 selector.
        for axis in (0,1):
            for high in (0,1):
                t=dest[i][y:y+bh,x:x+bw]
                edge=t[-1 if high else 0,:] if axis==0 else t[:,-1 if high else 0]
                for off,nb in ((2,3),(12,2)):
                    end=off+2*nb
                    v=np.zeros(len(edge),np.uint64)
                    for col in reversed(range(off,end)):v=v*256+edge[:,col].astype(np.uint64)
                    q=np.zeros_like(v)
                    for j in range(16):
                        src=4*(3*high)+(j%4) if not axis else (j//4)*4+3*high
                        q|=((v>>(nb*src))&((1<<nb)-1))<<(nb*j)
                    for col in range(off,end):edge[:,col]=(q>>(8*(col-off)))&255
        pos[key]=(i+base,4*x+4,4*y+4)
    return pos,b''.join(map(morton,dest))

def bake(layouts,pos):
    tracks=[];roots=[];frames=[];shifts=[];poses={};parents={}
    def key(q,index,shift):
        (x,y),(r,yt),(xr,b),(xl,yb)=q.xy
        assert x==xl and r==xr and y==yt and yb==b,(index,q)
        if q.slot is None:
            pg,l,t,u,v=255,0,0,0,0
        else:
            pg,xx,yy=pos[index,q.slot]
            l,t,u,v=q.uv
            assert all(int(j)==j for j in q.uv)
            l=int(l)+xx;t=int(t)+yy;u=int(u)+xx;v=int(v)+yy
        alpha=min(255,max(0,round(q.rgba[3]*255)))
        rgb=[round(255*f*(1-q.tint[3])) for f in q.rgba[:3]]
        plus=[round(255*f*q.tint[3]) for f in q.tint[:3]]
        assert min(plus)==max(plus)
        if plus[0]>0:assert min(rgb)==max(rgb) and pg!=255
        assert q.blend in (1,2) or not alpha,(index,q)
        dx,dy=shift
        return struct.pack('<5f4H8B',x-dx,y-dy,r-dx,b-dy,q.z,l,t,u,v,*rgb,alpha,pg,q.blend,plus[0],q.slot if not index and q.slot in (12,30) else 0)
    for index,(layout,art) in enumerate(layouts):
        layout=menu_layout(layout)
        for root,nodes in enumerate(layout.roots):
            begin=len(tracks)
            node={p.id:p for p in nodes}
            length=1
            for n in nodes:
                if n.action is None:continue
                a=layout.actions[n.action]
                length=max(length,*[c.frames if c and not c.loop else 1 for c in (a.position,a.color,a.scale,a.texture)])
            cache={}
            def frame(t):
                if t not in cache:cache[t]={q.node:q for q in layout.sample(root,t)}
                return cache[t]
            for j,q in frame(0).items():
                if q.slot is not None and q.slot<0:continue
                offsets=[(0.,0.)]
                act=layout.actions[q.action]
                loop={tr.frames for tr in (act.position,act.scale,act.color,act.texture) if tr and tr.loop and tr.frames>1}
                assert len(loop)<=1 and (not loop or length==1)
                count=next(iter(loop),length)
                par=node.get(node[j].parent)
                while par is not None:
                    if par.action is not None:
                        a=layout.actions[par.action]
                        if a.inherit&16 and a.position and a.position.loop and a.position.frames>1:
                            assert len(offsets)==1
                            x0,y0=a.position.sample(0)[:2]
                            offsets=[(a.position.sample(t)[0]-x0,a.position.sample(t)[1]-y0)
                                     for t in range(a.position.frames)]
                    par=node.get(par.parent)
                seq=[key(frame(t)[j],index,offsets[t%len(offsets)]) for t in range(count)]
                if not any(z[31]for z in seq):continue
                if not loop:
                    while len(seq)>1 and seq[-1]==seq[-2]:seq.pop()
                for tick in (1,7,9,12,15,20,30,39,70,99,233,269,471,1000,5371):
                    target=key(frame(tick)[j],index,offsets[tick%len(offsets)])
                    actual=seq[tick%len(seq) if loop else min(tick,len(seq)-1)]
                    assert actual[20:]==target[20:] and all(abs(x-y)<.003 for x,y in zip(struct.unpack_from('<5f',actual),struct.unpack_from('<5f',target))),(index,root,j,tick)
                st=tuple(seq)
                if st not in poses:poses[st]=len(frames);frames.extend(seq)
                ot=tuple(offsets)
                if ot not in parents:parents[ot]=len(shifts);shifts.extend(offsets)
                tracks.append((poses[st],len(seq)|(0x8000 if loop else 0),parents[ot],len(offsets)))
            roots.append((begin,len(tracks)-begin))
    print('FMC2',len(roots),len(tracks),len(frames),len(shifts),flush=True)
    assert len(roots)==131
    meta=struct.pack('<4s4I',b'FMC2',len(roots),len(tracks),len(frames),len(shifts))
    meta+=b''.join(struct.pack('<2H',*r)for r in roots)
    meta+=b''.join(struct.pack('<4H',*r)for r in tracks)
    meta+=b''.join(frames)+b''.join(struct.pack('<2f',*d)for d in shifts)
    assert len(meta)<=META,len(meta)
    return meta.ljust(META,b'\0')

def build(sets,get,output):
    common={(i,k):p for i,(_,art) in enumerate(sets)for k,p in enumerate(art) if i or k not in TEXT}
    pos,blob=packpages(COMMON,common,0)
    with output.open('wb') as f:
        f.write(blob)
        for lang in LANG:
            lay,bank=get(lang)
            assert all(bank[k].mips[0]==p.mips[0]for (i,k),p in common.items() if not i)
            slots,graphics=packpages(LANGPAGE,{(0,k):bank[k] for k in sorted(TEXT)},len(COMMON))
            f.write(bake([(lay,bank)]+sets[1:],pos|slots))
            f.write(graphics)
    assert output.stat().st_size==53*1048576

if __name__=='__main__':
    import sys
    cp=Cpk(Path(sys.argv[1]))
    def top(lang):return load_ui(cp,'UIMIN_TOP',lang)
    build([top('SP')]+[load_ui(cp,'UIMIN_CR%d'%n)for n in (1,2,3)],top,Path(sys.argv[2]))
