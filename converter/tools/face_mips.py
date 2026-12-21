"""Preserve original Face01+ PAL diffuse and tone-alpha mips in a sidecar."""
from pathlib import Path
import numpy as np
from PIL import Image
from cpk import Cpk
from mesh import read_nux
from ntxr import surfaces
from faces import DRAMA_FACE
from actor_mips import transpose_blocks,rect,order,decode,check
import csv,struct,argparse

ROOT=Path(__file__).resolve().parents[1]
BANK_BYTES=2752512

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
    def one(a,b,w,m0,m1,edges,size):
        args=[-a,size-b]
        if a<0 and not m0:args.insert(0,0)
        if b>w and not m1:args.insert(0,size-w)
        for x,y in edges:args.extend([y-a,x-b])
        for shift in dict.fromkeys(args):
            start,end=a+shift,b+shift
            if (start<0 and (m0 or shift!=0)) or (end>size and (m1 or shift+w!=size)):continue
            yield shift,max(start,0),min(end,size)
    def place(placed,pending):
        if not pending:return placed
        for key in pending:
            l,t,r,b,w,wrap=boxes[key]
            xs=list(one(l,r,w,wrap[0],wrap[2],[(p[2],p[4])for p in placed.values()],128))
            ys=list(one(t,b,w,wrap[1],wrap[3],[(p[3],p[5])for p in placed.values()],64))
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


def verify(image,original,uv,offset,swap):
    ny,nx=original.shape[:2]
    l,t=np.floor(uv.min(0)-.5).astype(int)
    r,b=np.ceil(uv.max(0)+.5).astype(int)
    x,y=np.arange(l,r),np.arange(t,b)
    # All PAL Face 16308800 samplers repeat in U and V.
    if swap:image=image.transpose(1,0,2);offset=offset[::-1]
    dx=x+offset[0];dy=y+offset[1]
    check(dx.min()>=0 and dy.min()>=0 and dx.max()<image.shape[1] and dy.max()<image.shape[0],
          'Atlas border sampled')
    return np.array_equal(image[dy[:,None],dx],original[(y%ny)[:,None],x%nx])

def swizzle(atlas):
    # GXM rectangular swizzling uses square Morton tiles, first the
    # low-X half, then high X. Cross-check the address of every block
    # against the independent square-order reduction in face.inc.
    n=atlas.shape[0]
    check(atlas.shape==(n,2*n,16),'BC3 shape')
    packed=np.empty((2,n*n,16),dtype='u1')
    square=order(n)
    for k in range(2):
        packed[k,square]=atlas[:,n*k:n*(k+1)]
    addr=order(2*n)[:n]
    relative=(addr&(n*n-1))|((addr&(2*n*n))>>1)
    restored=packed.reshape(-1,16)[relative]
    check(np.array_equal(restored,atlas),'swizzle')
    return packed.tobytes(),decode(restored.tobytes(),n*8,n*4)

def one(data,archive,row,faces,offsets,out):
    model=int(row['model'])
    actor=row['name'];stem=actor+row['code']
    src=archive.read(f'PAC/CMN/CH/{actor}/{stem}.NUX')
    mm=read_nux(src)
    tex={s.gid:s for s in surfaces(src)}
    ss={};verts={};meshes={m.id:m.groups for m in mm[1:]}
    all_attrs=[];records=[];tot=0
    faces.seek(offsets[model])
    h=struct.unpack('<24I',faces.read(96))
    faces.seek(h[5]+2048*h[6],1)
    for i in range(1,9):
        j=DRAMA_FACE.get(stem,i) if i==8 else i
        nv,ni=h[5+2*i:7+2*i]
        check((j in meshes)==(nv!=0),(stem,i,j,nv))
        if not nv:continue
        raw=faces.read((40*nv+2*ni+15)&~15)
        attrs=np.frombuffer(raw,'<f4',3*nv,24*nv).reshape(nv,3).copy()
        idx=np.frombuffer(raw,'<u2',ni,40*nv)
        # Keep the previous post-load UV of slots not using this atlas.
        # Eye and reflection coordinates are still replaced by MAT1.
        attrs[attrs[:,2]<=1,1]*=2
        cursor=0
        written=np.zeros(nv,bool)
        for gi,g in enumerate(meshes[j]):
            mat=g.materials[0]
            surf=tex[g.texture_ids[-1]]
            source=g.triangles.ravel()
            target=idx[cursor:cursor+len(source)];cursor+=len(source)
            di,first,inv=np.unique(target,return_index=True,return_inverse=True)
            si=source[first]
            check(not written[di].any() and np.array_equal(si[inv.ravel()],source),(stem,i,gi))
            written[di]=True
            if mat.flags not in (0x16308800,0x16308801):continue
            sampler=mat.textures[-1]
            check(surf.fmt==2 and mat.flags==0x16308800 and len(surf.mips)==3 and
                  surf.width==surf.height and sampler.wrap_s==sampler.wrap_t==0,(stem,i,gi))
            uv=g.uv[si].astype('f8')*surf.width
            key=(i,j,gi)
            # Both of Ginyu's 1024 maps cross the repeat border on
            # 256-high mip 2. Split the UV period only at a proven empty
            # band. No triangle is cut, no vertex needs duplicating.
            if stem=='BCGNY000':
                shift=uv[:,1]>512
                per_tri=shift[inv.ravel()].reshape(-1,3)
                check(np.all(per_tri==per_tri[:,:1]),(stem,i,gi,'seam triangle'))
                uv[shift,1]-=surf.height
            ss.setdefault(surf.gid,[]).append((surf.width,uv,0,key))
            verts[key]=attrs,di
        check(cursor==ni and written.all(),(stem,i,'index count'))
        all_attrs.append(attrs)
        tot+=nv
    check(faces.tell()==offsets[model+1] and tot and ss,(stem,'bank'))
    boxes,ids,placed,trans=arrange(ss)
    for level in range(3):
        size=2048>>level
        grid=size//4
        atlas=np.zeros((grid//2,grid,16),'u1')
        busy=np.zeros((grid//2,grid),bool)
        mul=4>>level
        for key,(dx,dy,l,t,r,b) in placed.items():
            gid=key[0];surf=tex[gid]
            n=(surf.width>>level)//4
            orig=np.frombuffer(surf.mips[level],'u1').reshape(n,n,16)
            if key==trans:orig=transpose_blocks(orig)
            box=(mul*(l-dx),mul*(t-dy),mul*(r-dx),mul*(b-dy))
            dest=np.s_[mul*t:mul*b,mul*l:mul*r]
            check(not busy[dest].any(),(stem,'overlap'))
            busy[dest]=True
            atlas[dest]=rect(orig,box,[True]*4)
        buf,pixels=swizzle(atlas)
        for gid,items in ss.items():
            original=decode(tex[gid].mips[level],tex[gid].width>>level)
            for width,uv,_,gi in items:
                key=ids[gi]
                offset=np.asarray(placed[key][:2],int)*(16>>level)
                swap=key==trans
                check(verify(pixels,original,uv/(1<<level),offset,swap),(stem,gi,level,'texel'))
                if level==0:
                    attrs,di=verts[gi]
                    xy=((uv[:,::-1] if swap else uv)+offset)/(2048,1024)
                    check(np.array_equal(xy,xy.astype('f4')),(stem,gi,'UV precision'))
                    attrs[di,:2]=xy
                    old=attrs[di,2].copy()
                    z=16+16*old
                    attrs[di,2]=z
                    check(np.all(z>14) and np.array_equal(z,z.astype('f2')) and
                          np.array_equal(z/16-1,old),(stem,gi,'ramp precision'))
                    records.append((model,stem,*gi,f'{gid:08X}',width,int(swap),
                                    *offset,len(di),float(old[0]),float(z[0])))
        out.write(buf)
    for xyz in all_attrs:
        out.write(xyz.tobytes())
    return tot,records

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--base',type=Path,default=ROOT)
    parser.add_argument('--out',type=Path,default=ROOT/'build/data/faces.mip')
    parser.add_argument('--report',type=Path,default=ROOT/'tests/faces_mips.tsv')
    args=parser.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    with (args.base/'tests/models.tsv').open('r',encoding='utf8') as f:
        models=list(csv.DictReader(f,delimiter='\t'))
    check(len(models)==58,'model count')
    archive=Cpk(args.archive)
    report=[]
    with args.out.open('wb') as fp,(args.base/'build/data/faces.bin').open('rb') as src:
        src_offsets=struct.unpack('<59I',src.read(59*4))
        fp.write(bytes(244));offsets=[fp.tell()]
        for i,row in enumerate(models):
            check(i==int(row['model']),'model order')
            nv,checked=one(args.base/'build/data',archive,row,src,src_offsets,fp)
            report.extend(checked)
            check(fp.tell()==offsets[-1]+BANK_BYTES+nv*12,i)
            offsets.append(fp.tell())
            print(i,checked[0][1],len(checked),nv,fp.tell(),flush=True)
        fp.seek(0)
        fp.write(struct.pack('<4s60I',b'FMP1',58,*offsets))
    with args.report.open('w',encoding='ascii',newline='') as f:
        wr=csv.writer(f,delimiter='\t',lineterminator='\n')
        wr.writerow('model stem expression face group gid width transpose dx dy vertices ramp marker'.split())
        wr.writerows(report)
    print('FMP1 bytes',offsets[-1],'groups',len(report),'validated group-level pairs',3*len(report))
    print('Marker range',min(q[-1] for q in report),max(q[-1] for q in report))

if __name__=='__main__':main()
