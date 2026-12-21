"""Pack animated PAL main/submenu artwork as native swizzled BC3 with AMA clips."""
import argparse
import struct
from collections import defaultdict
from pathlib import Path
import numpy as np
from ui import Cpk,load_ui
from portraits import morton

ROOT=Path(__file__).resolve().parents[1]
PAGES=[(1024,1024),(512,512),(512,256),(256,256),(256,128)]
SIZE=24*1024*1024
META=SIZE-sum(w*h*16 for w,h in PAGES)
ORDER=(0,1,3,4,2,5)

def tracks(layout,root,fixed):
    """Factor parent translation out of each local loop. A 134-frame shake and
    240-frame parent have a 16080-frame joint period. Preserve both phases."""
    at=[layout.sample(root, fixed or 0)]
    nodes={n.id:n for n in layout.roots[root]}
    for j,q in enumerate(at[0]):
        action=layout.actions[q.action]
        if q.slot is not None and (q.slot<0 or q.slot in (12,30)):
            continue
        period=1
        offsets=[(0.,0.)]
        if fixed is None:
            periods={t.frames for t in (action.position,action.scale,action.color)
                     if t and t.loop and t.frames>1}
            assert len(periods)<=1,(root,q.action,periods)
            period=next(iter(periods),1)
            p=nodes.get(nodes[q.node].parent)
            while p is not None:
                if p.action is not None:
                    a=layout.actions[p.action]
                    if a.inherit&16 and a.position and a.position.loop and a.position.frames>1:
                        assert len(offsets)==1
                        x,y=a.position.sample(0)[:2]
                        offsets=[(a.position.sample(t)[0]-x,a.position.sample(t)[1]-y)
                                 for t in range(a.position.frames)]
                p=nodes.get(p.parent)
        uv=tuple(map(int,q.uv)) if q.uv else (0,0,1,1)
        w,h=uv[2]-uv[0],uv[3]-uv[1]
        assert w>0 and h>0
        while len(at)<period:at.append(layout.sample(root,len(at)))
        poses=[]
        for t in range(period):
            z=at[t][j]
            assert (z.slot,z.uv,z.tint,z.blend,z.rgba[:3])==(q.slot,q.uv,q.tint,q.blend,q.rgba[:3])
            (l,u),(r,v),(a,b),(m,n)=z.xy
            assert l==m and r==a and u==v and b==n and r>l and b>u,(root,z)
            dx,dy=offsets[t%len(offsets)]
            poses.append((l-dx,u-dy,(r-l)/w,(b-u)/h,z.rgba[3]))
        if max(f[-1] for f in poses)<=0:continue
        if fixed is None:
            for t in (0,23,60,74,135,180,239,256,470,721,1234,9876):
                z=layout.sample(root,t)[j]
                x,y,sx,sy,alpha=poses[t%period]
                dx,dy=offsets[t%len(offsets)]
                assert max(abs(a-b) for a,b in zip((x+dx,y+dy,x+dx+w*sx,y+dy+h*sy,alpha),
                           z.xy[0]+z.xy[2]+(z.rgba[3],)))<.0001,(root,q.action,t)
        yield q,uv,poses,offsets

def collect(cpk):
    top,bank=load_ui(cpk,'UIMIN_TOP')
    chars=[load_ui(cpk,'UIMIN_CR%d'%k) for k in (1,2,3)]
    def frames(page,arc):
        sub,i=divmod(page,6)
        k=ORDER[i]
        if sub:yield 0,top,bank,65+k,None
        else:
            yield 0,top,bank,9+5*k,None
            yield 0,top,bank,12+5*ORDER[(i+1)%6],55
            yield 0,top,bank,58,55
        if not i:
            a,b=chars[arc]
            yield arc+1,a,b,8 if sub else 1,None
    scenes=[];slots={};areas=defaultdict(list)
    for pg,arc in [(p,0)for p in range(12)]+[(p,a)for p in (0,6)for a in (1,2)]:
        layers=[]
        for src,layout,art,root,start in frames(pg,arc):
            for q,uv,steps,offsets in tracks(layout,root,start):
                tag=(src,q.slot,q.tint[3]>0)
                ox,oy,r,b=uv
                xo,yo=np.array(offsets).T
                # Conservative union for every combination of loop phases.
                bounds=[]
                for x,y,sx,sy,opacity in steps:
                    if opacity<=0:continue
                    l=max(ox,ox+int((-x-max(xo))/sx)-1)
                    t=max(oy,oy+int((-y-max(yo))/sy)-1)
                    u=min(r,ox+int((1280-x-min(xo))/sx)+2)
                    v=min(b,oy+int((720-y-min(yo))/sy)+2)
                    if u>l and v>t:bounds.append(((l,t),(u,v)))
                if not bounds:continue
                if q.slot is not None:
                    assert q.tint[3]==0 or q.tint==(1,1,1,1)
                    slots[tag]=art[q.slot]
                    areas[tag].extend(bounds)
                rgb=sum(round(v*255)<<shift for v,shift in zip(q.rgba[:3],(16,8,0)))
                layers.append((tag,steps,offsets,uv,q.blend,rgb))
        scenes.append(layers)
    pix={tag:np.asarray(p.pixels())[:,:,3]for tag,p in slots.items()}
    return scenes,slots,areas,pix

def boxes(tags,pix,t):
 out=[]
 for key,rs in tags.items():
    a=pix[key]
    h,w=a.shape
    visible=np.zeros((h,w),np.uint8)
    for (x,y),(r,b) in rs:
        visible[max(0,y):b,max(0,x):r]=1
    # Only blocks that can affect a visible texel under bilinear filtering.
    alpha=np.pad((a>0),1)
    occupied=visible & np.logical_or.reduce([alpha[yy:yy+h,xx:xx+w]for yy in range(3)for xx in range(3)])
    blocks=occupied.reshape(h//4,4,w//4,4).max(axis=(1,3))
    for j in range(0,h//4,t):
      for i in range(0,w//4,t):
        y,x=np.where(blocks[j:j+t,i:i+t])
        if not len(x):continue
        lo,hi=i+int(x.min()),j+int(y.min())
        bw,bh=int(x.max()-x.min()+1),int(y.max()-y.min()+1)
        out.append((bw+2,bh+2,lo,hi,key))
 return out

def pack(items,pages,method=0,sort=0):
 # In compressed blocks.
 free=[(0,0,x,y,k)for k,(x,y) in enumerate(pages)]
 key=[lambda t:t[0]*t[1],lambda t:max(t[:2]),lambda t:t[1],lambda t:min(t[:2])][sort]
 out=[]
 for item in sorted(items,key=key,reverse=True):
    w,h=item[:2]
    choices=[]
    for i,(l,u,r,b,k) in enumerate(free):
        dw,dh=r-l-w,b-u-h
        if dw>=0 and dh>=0:
            score=[min(dw,dh),dw*dh+h*dw+w*dh,max(dw,dh),u][method]
            choices.append((score,max(dw,dh),k,i))
    if not choices:return len(out),out
    i=min(choices)[3];x,y,r,b,n=free[i]
    out.append((*item,x,y,n))
    R,B=x+w,y+h
    old=[];new=[]
    for l,u,r,b,k in free:
        if n!=k or R<=l or x>=r or B<=u or y>=b:
            old.append((l,u,r,b,k));continue
        if x>l:new.append((l,u,x,b,k))
        if R<r:new.append((R,u,r,b,k))
        if y>u:new.append((l,u,r,y,k))
        if B<b:new.append((l,B,r,b,k))
    for i,(l,u,r,b,k)in enumerate(new):
        if not any(j!=i and k==o and m<=l and t<=u and f>=r and g>=b for j,(m,t,f,g,o) in enumerate(new)) and not any(k==o and m<=l and t<=u and f>=r and g>=b for m,t,f,g,o in old):old.append(new[i])
    free=old
 return len(out),out

def compose(cpk):
    scenes,slots,areas,pix=collect(cpk)
    for side in (80,72,64,56):
        items=boxes(areas,pix,side)
        count,placed=pack(items,PAGES)
        if count==len(items):break
    else:raise ValueError('Too many PAL tiles')
    print('FMA1 tiles',len(items),'occupied',sum(i[0]*i[1]*16 for i in items),'side',side)
    planes=[np.zeros((h,w,16),np.uint8)for w,h in PAGES]
    regions=defaultdict(list)
    for bw,bh,s,t,tag,x,y,n in placed:
        data=slots[tag]
        assert data.fmt==2
        w,h=data.width//4,data.height//4
        raw=np.frombuffer(data.mips[0],np.uint8,count=w*h*16).reshape(h,w,16)
        # 4px border including source neighbours for filtering across tiles.
        xx=np.arange(s-1,s+bw-1).clip(0,w-1)
        yy=np.arange(t-1,t+bh-1).clip(0,h-1)
        tile=raw[np.ix_(yy,xx)]
        if tag[2]:
            tile[:,:,8:12]=255
            tile[:,:,12:]=0
        plane=planes[n];plane[y:y+bh,x:x+bw]=tile
        regions[tag].append((n,4*s,4*t,4*(bw-2),4*(bh-2),4*(x+1),4*(y+1)))
    # Check all tile interiors and their alpha channels after packing.
    for tag,art in slots.items():
        raw=np.frombuffer(art.mips[0],np.uint8,count=art.width*art.height).reshape(art.height//4,art.width//4,16)
        coverage=np.zeros((art.height,art.width),bool)
        for n,s,t,w,h,x,y in regions[tag]:
            coverage[t:t+h,s:s+w]=True
            stop=8 if tag[2] else 16
            assert np.array_equal(planes[n][y//4:(y+h)//4,x//4:(x+w)//4,:stop],raw[t//4:(t+h)//4,s//4:(s+w)//4,:stop])
        a=np.pad(pix[tag]>0,1)
        active=np.logical_or.reduce([a[yy:yy+art.height,xx:xx+art.width]for xx in range(3)for yy in range(3)])
        for (l,t),(r,b) in areas[tag]:
            assert not np.any((active&~coverage)[t:b,l:r])
    head=bytearray(struct.pack('<4sIII',b'FMA1',SIZE,12,3))+bytearray(16*8)
    def put(blob):
        p=len(head);head.extend(blob);return p
    for i,layers in enumerate(scenes):
        rec=[]
        for tag,poses,offsets,(l,t,r,b),blend,rgb in layers:
            tiles=[]
            if tag[1] is not None:
                for n,s,u,w,h,x,y in sorted(regions[tag]):
                    j=max(s,l);k=max(u,t)
                    a=min(s+w,r);d=min(u+h,b)
                    if a>j and d>k:tiles.append((n,j-l,k-t,a-j,d-k,x+j-s,y+k-u,0))
                if not tiles: continue
            assert blend in (1,2)
            pi=put(b''.join(struct.pack('<5f',*p) for p in poses))
            oi=put(b''.join(struct.pack('<2f',*p) for p in offsets))
            ti=put(b''.join(struct.pack('<8H',*p) for p in tiles))
            rec.append(struct.pack('<8I',pi,len(poses),oi,len(offsets),ti,len(tiles),blend,rgb))
        struct.pack_into('<2I',head,16+8*i,put(b''.join(rec)),len(rec))
    print('FMA1 metadata',len(head),'max commands',max(map(len,scenes)))
    assert len(head)<=META
    content=head.ljust(META,b'\0')+b''.join(morton(v)for v in planes)
    assert len(content)==SIZE
    return content

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cpk',type=Path)
    parser.add_argument('out',type=Path,nargs='?',default=ROOT/'build/data/main_motion.pal')
    parser.add_argument('--check',action='store_true')
    ns=parser.parse_args()
    buf=compose(Cpk(ns.cpk))
    if ns.check:
        if ns.out.read_bytes()!=buf:raise SystemExit('FMA1 mismatch')
    else:ns.out.write_bytes(buf)
    print('FMA1',ns.out,len(buf))
if __name__=='__main__':main()
