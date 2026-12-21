"""Preserve original actor BC3 levels 0/1/2 for the APV/BVG5 renderer."""
import argparse,csv,struct
from pathlib import Path
from functools import lru_cache
import numpy as np
from PIL import Image
from mesh import read_nux
from ntxr import surfaces
from cpk import Cpk
from posebank import HEADER,MAP
from ubc_actor import replicate

ROOT=Path(__file__).resolve().parents[1]
BANK_BYTES=5505024

def check(ok,why):
    if not ok: raise ValueError(why)

def islands(ss):
    boxes={};target={}
    for gid,items in ss.items():
        w=items[0][0]
        border={}
        for width,uv,mode,gi in items:
            lo=np.min(uv,axis=0);hi=np.max(uv,axis=0)
            ext=np.r_[lo<2,hi>w-2]
            for i in np.where(ext)[0]:border.setdefault(i,set()).add(mode)
        conflict=any(len(modes)>1 for modes in border.values())
        for width,uv,mode,gi in items:
            item=(gid,mode if conflict else -1)
            target[gi]=item
            l,t=np.floor((uv.min(0)-2)/16).astype('i4').tolist()
            r,b=np.ceil((uv.max(0)+2)/16).astype('i4').tolist()
            left,top,right,bottom,_,wrap=boxes.get(item,(w,w,0,0,w//16,[False]*4))
            if mode==0:
                for i,outside in enumerate((l<0,t<0,r>w//16,b>w//16)):
                    if outside:wrap[i]=True
            boxes[item]=(min(l,left),min(t,top),max(r,right),max(b,bottom),w//16,wrap)
    return boxes,target

def align(boxes,valid):
    def one(a,b,w,m0,m1,edges):
        args=[-a,128-b]
        if a<0 and not m0:args.insert(0,0)
        if b>w and not m1:args.insert(0,128-w)
        for x,y in edges:args.extend([y-a,x-b])
        for shift in dict.fromkeys(args):
            start,end=a+shift,b+shift
            if (start<0 and (m0 or shift!=0)) or (end>128 and (m1 or shift+w!=128)):continue
            yield shift,max(start,0),min(end,128)
    def place(placed,pending):
        if not pending:return placed
        for key in pending:
            l,t,r,b,w,wrap=boxes[key]
            xs=list(one(l,r,w,wrap[0],wrap[2],[(p[2],p[4])for p in placed.values()]))
            ys=list(one(t,b,w,wrap[1],wrap[3],[(p[3],p[5])for p in placed.values()]))
            for dy,y1,y2 in ys:
                if dy not in valid[key][1]:continue
                for dx,x1,x2 in xs:
                    if dx not in valid[key][0]:continue
                    if any(x1<r and x2>l and y1<b and y2>t for _,_,l,t,r,b in placed.values()):continue
                    p=place({**placed,key:(dx,dy,x1,y1,x2,y2)},[k for k in pending if k!=key])
                    if p:return p
    return place({},sorted(boxes,key=lambda k:(min(map(len,valid[k]))<100 and -1 or 0,-boxes[k][4])))


def arrange(ss):
    boxes,ids=islands(ss)
    legal={}
    for key in boxes:
        alluv=np.concatenate([uv for _,uv,_,gi in ss[key[0]] if ids[gi]==key])
        legal[key]=[]
        for xy in alluv.T:
            values=xy[:,None]+16*np.arange(-64,128)
            legal[key].append(set(np.flatnonzero(np.all(values==values.astype('f4'),axis=0))-64))
    for trans in [None]+list(boxes):
        bb=boxes.copy();good=legal.copy()
        if trans:
            l,t,r,b,w,a=boxes[trans]
            bb[trans]=(t,l,b,r,w,[a[1],a[0],a[3],a[2]])
            good[trans]=legal[trans][::-1]
        placed=align(bb,good)
        if placed:return bb,ids,placed,trans
    raise ValueError('No lossless placement')

def transpose_blocks(blocks):
    # Swizzle only selectors and block addresses. RGB and alpha endpoints
    # are invariant under the transpose. Ginyu needs this extra layout.
    blocks=blocks.transpose(1,0,2).copy()
    for i,j,bits in ((2,8,3),(12,16,2)):
        body=blocks[:,:,i:j]
        word=np.zeros(body.shape[:2],dtype='u8')
        for k in range(j-i):word|=body[:,:,k].astype('u8')<<(8*k)
        trans=np.zeros_like(word)
        for k in range(16):
            p=(k%4)*4+k//4
            trans|=((word>>(p*bits))&((1<<bits)-1))<<(k*bits)
        for k in range(j-i):body[:,:,k]=trans>>(8*k)
    return blocks

def rect(blocks,box,wrap):
    l,t,r,b=box
    ny,nx=blocks.shape[:2]
    xx=np.arange(l,r);yy=np.arange(t,b)
    # Opposite sides can have different wrap requests when a face and the
    # body share the same source but only one uses a particular border.
    x=np.clip(xx,0,nx-1);y=np.clip(yy,0,ny-1)
    if wrap[0]:x[xx<0]=xx[xx<0]%nx
    if wrap[1]:y[yy<0]=yy[yy<0]%ny
    if wrap[2]:x[xx>=nx]=xx[xx>=nx]%nx
    if wrap[3]:y[yy>=ny]=yy[yy>=ny]%ny
    out=blocks[y[:,None],x]
    col=((xx<0)&(not wrap[0]))|((xx>=nx)&(not wrap[2]))
    row=((yy<0)&(not wrap[1]))|((yy>=ny)&(not wrap[3]))
    for j,i in np.argwhere(row[:,None]|col):
        xe=(0 if xx[i]<0 else 3) if col[i] else None
        ye=(0 if yy[j]<0 else 3) if row[j] else None
        out[j,i]=np.frombuffer(replicate(bytes(out[j,i]),xe,ye),'u1')
    return out

@lru_cache(maxsize=3)
def order(size):
    q=np.arange(size,dtype='u4')
    spread=sum(((q>>k)&1)<<(2*k)for k in range(9))
    return spread[:,None]|(spread[None,:]<<1)

def decode(buf,n,ny=None):
    return np.asarray(Image.frombytes('RGBA',(n,ny or n),buf,'bcn',(3,'DXT5')))

def verify(image,original,uv,offset,swap,wrap):
    # Verify all 4 channels including cel-tone alpha in the entire
    # bilinear domain of every group, also outside the nominal image.
    ny,nx=original.shape[:2]
    l,t=np.floor(uv.min(0)-.5).astype(int)
    r,b=np.ceil(uv.max(0)+.5).astype(int)
    x,y=np.arange(l,r),np.arange(t,b)
    dest=image
    if swap:dest=image.transpose(1,0,2);offset=offset[::-1]
    dx=np.clip(x+offset[0],0,len(image)-1)
    dy=np.clip(y+offset[1],0,len(image)-1)
    sampled=dest[dy[:,None],dx]
    a=x%nx if not wrap else np.clip(x,0,nx-1)
    b=y%ny if not wrap else np.clip(y,0,ny-1)
    return np.array_equal(sampled,original[b[:,None],a])

def one(data,archive,row,fp):
    aid=int(row['actor']);form=int(row['code']);actor=row['name']
    name=actor+row['code']
    src=data/(f'form{aid}_{form}.bvg' if form else f'fighter{aid}.bvg')
    with src.open('rb') as f:
        tag,nv,ni,nf,w,h,rw,rh=HEADER.unpack(f.read(HEADER.size))
        check(tag==b'BVG5' and w==h==2048,src)
        f.seek(MAP.size+w*h+rw*rh*4,1)
        idx=np.frombuffer(f.read(2*ni),'<u2')
        attrs=np.frombuffer(f.read(12*nv),'<f4').copy().reshape(nv,3)
    raw=archive.read(f'PAC/CMN/CH/{actor}/{name}.NUX')
    tex={t.gid:t for t in surfaces(raw)}
    mm=read_nux(raw)
    gs=mm[0].groups+next(m for m in mm[1:]if m.id==0).groups
    ss={};verts={};base=cursor=0
    for gi,g in enumerate(gs):
        m=g.materials[0]
        cursor_next=cursor+g.triangles.size
        d=idx[cursor:cursor_next]
        if m.flags in (0x16308800,0x16308801):
            t=tex[g.texture_ids[-1]]
            if t.fmt==2:
                sampler=m.textures[-1]
                check(len(t.mips)==3,(name,gi,t.gid))
                check(sampler.wrap_s==sampler.wrap_t and sampler.wrap_s in (0,2),(name,gi,sampler))
                check(np.array_equal(g.triangles.astype(int).ravel()+base,d),(name,gi,'BVG winding'))
                uv=g.uv.astype('f8')*(t.width,t.height)
                # GHM022 group 10 reaches -0.541 base texels on clamped U.
                pad=2 if sampler.wrap_s==2 else 0
                check(np.min(uv)>=-pad and np.all(uv<=(np.array([t.width,t.height])+pad)),(name,gi,'UV'))
                check(t.width==t.height or (sampler.wrap_s==2 and t.width>=t.height),(name,gi,'non-square mode'))
                ss.setdefault(t.gid,[]).append((t.width,uv,sampler.wrap_s,gi))
                verts[gi]=slice(base,base+len(g.positions))
        base+=len(g.positions);cursor=cursor_next
    check(cursor==ni and base in (nv,nv-4),(name,'index size'))
    boxes,ids,placed,trans=arrange(ss)
    report=[]
    for level in range(3):
        size=2048>>level
        grid=size//4
        atlas=np.zeros((grid,grid,16),'u1')
        busy=np.zeros((grid,grid),bool)
        mul=4>>level
        for key,(dx,dy,l,t,r,b) in placed.items():
            gid=key[0];image=tex[gid]
            n=(image.width>>level)//4
            orig=np.frombuffer(image.mips[level],'u1').reshape(-1,n,16)
            if key==trans:orig=transpose_blocks(orig)
            wrap=boxes[key][-1]
            src=(mul*(l-dx),mul*(t-dy),mul*(r-dx),mul*(b-dy))
            dest=np.s_[mul*t:mul*b,mul*l:mul*r]
            check(not busy[dest].any(),(name,'overlap'))
            busy[dest]=True
            atlas[dest]=rect(orig,src,wrap)
        swizzled=np.empty((grid*grid,16),'u1')
        swizzled[order(grid)]=atlas
        pixels=decode(swizzled[order(grid)].tobytes(),size)
        for gid,items in ss.items():
            original=decode(tex[gid].mips[level],tex[gid].width>>level,tex[gid].height>>level)
            for width,uv,mode,gi in items:
                key=ids[gi]
                offset=np.asarray(placed[key][:2],int)*(16>>level)
                swap=key==trans
                check(verify(pixels,original,uv/(1<<level),offset,swap,mode),(name,gi,level,'texel'))
                if level==0:
                    out=attrs[verts[gi]]
                    xy=((uv[:,::-1] if swap else uv)+offset)/2048
                    check(np.array_equal(xy,xy.astype('f4')),(name,gi,'UV precision'))
                    out[:,:2]=xy
                    old=out[:,2].copy()
                    out[:,2]=16+16*old
                    z=out[:,2]
                    check(np.all(z>14) and np.array_equal(z,z.astype('f2')) and
                          np.array_equal(z/16-1,old),(name,gi,'ramp precision'))
                    report.append((row['model'],name,gi,f'{gs[gi].materials[0].flags:08X}',f'{gid:08X}',width,mode,int(swap),
                                   *offset,len(out),float(old[0]),float(z[0])))
        fp.write(swizzled.tobytes())
    fp.write(attrs.tobytes())
    return nv,report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--base',type=Path,default=ROOT)
    parser.add_argument('--out',type=Path,default=ROOT/'build/data/actors.mip')
    parser.add_argument('--report',type=Path,default=ROOT/'tests/actors_mips.tsv')
    args=parser.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    with (args.base/'tests/models.tsv').open('r',encoding='utf8') as f:
        models=list(csv.DictReader(f,delimiter='\t'))
    check(len(models)==58,'model count')
    archive=Cpk(args.archive)
    report=[]
    with args.out.open('wb') as fp:
        fp.write(bytes(244));offsets=[fp.tell()]
        for i,row in enumerate(models):
            check(i==int(row['model']),'model order')
            nv,checked=one(args.base/'build/data',archive,row,fp)
            report.extend(checked)
            check(fp.tell()==offsets[-1]+BANK_BYTES+nv*12,i)
            offsets.append(fp.tell())
            print(i,checked[0][1],len(checked),nv,fp.tell(),flush=True)
        fp.seek(0)
        fp.write(struct.pack('<4s60I',b'MIP1',58,*offsets))
    with args.report.open('w',encoding='ascii',newline='') as f:
        wr=csv.writer(f,delimiter='\t',lineterminator='\n')
        wr.writerow('model stem group material gid width wrap transpose dx dy vertices ramp marker'.split())
        wr.writerows(report)
    print('MIP1 bytes',offsets[-1],'groups',len(report),'validated group-level pairs',3*len(report))
    print('Marker range',min(q[-1] for q in report),max(q[-1] for q in report))

if __name__=='__main__':main()
