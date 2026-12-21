"""PAL 010..014 second colours, built against the final BVG5, MIP1, FMP1 and MAT1 files."""
from pathlib import Path
import argparse, csv, struct, hashlib, zlib
import numpy as np
from cpk import Cpk
from mesh import read_nux
from ntxr import surfaces
from posebank import HEADER, MAP
from faces import DRAMA_FACE
from actor_mips import order, rect, transpose_blocks, check
import materials

ROOT=Path(__file__).resolve().parents[1]
def rows(base,name):
    with (base/'tests'/(name+'.tsv')).open('r',encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f,delimiter='\t'))

def nux(cpk,name,code):
    b=cpk.read(f'PAC/CMN/CH/{name}/{name}{code:03d}.NUX')
    return {m.id:m.groups for m in read_nux(b)}, {s.gid:s for s in surfaces(b)}

def mips(data,face,model):
    with (data/('faces.mip' if face else 'actors.mip')).open('rb') as f:
        m,k,*d=struct.unpack('<4s60I',f.read(244))
        check(k==58 and m==(b'FMP1' if face else b'MIP1'),m)
        f.seek(d[model])
        return f.read(d[model+1]-d[model])

class Mirror:
    """Reserve new padded BC1 tiles only in unoccupied MAT1 space."""
    def __init__(self, base):
        data=(base/'build/data/materials.bin').read_bytes()
        check(data[:4]==b'MAT1' and data[4:8]==hashlib.sha256(data[8:]).digest()[:4],'MAT1 tag')
        self.original=data[-4194304:-2097152]
        self.plane=np.frombuffer(self.original,'<u8').copy()
        self.attrs=np.frombuffer(data[8:-4194304],'<f4').reshape(-1,3)
        self.index={}
        self.tiles={}
        self.busy=np.zeros((512,512),bool)
        for t in rows(base,'materials'):
            key=int(t['model']),int(t['expression'])
            self.index.setdefault(key,[]).append(tuple(int(t[k]) for k in ('first','count','source')))
            if int(t['unit'])==2:
                x,y,w=(int(t[k])//4 for k in ('originX','originY','size'))
                self.busy[y-1:y+w+1,x-1:x+w+1]=True
        check(not self.plane[order(512)[~self.busy]].any(),'unlisted MAT1 reflection')
    def patch(self,m,e,uv):
        for start,count,src in self.index.get((m,e),()):
            uv[start:start+count]=self.attrs[src:src+count]
    def get(self,t,mode):
        key=True,t.fmt,t.width,mode,hashlib.sha256(t.mips[0]).digest()
        if key in self.tiles:return self.tiles[key]
        n=t.width//4
        raw,pos=materials.sheet({key:t},{key:(0,0,n,n)},True)
        x,y,a=pos[key]
        check((x,y)==(4,4),'tile start')
        tile=np.frombuffer(raw,'<u8')[order(512)[:n+2,:n+2]]
        # Preserve room for the two 512x512 reflected maps even if 256s occur first.
        places=[(0,332),(130,332)] if n==128 else [(x,y) for y in (332,398) for x in (260,326,392)]
        x,y=next((x,y) for x,y in places if not self.busy[y:y+n+2,x:x+n+2].any())
        self.busy[y:y+n+2,x:x+n+2]=True
        dest=order(512)[y:y+n+2,x:x+n+2]
        check(not self.plane[dest].any(),'MAT1 overlap')
        self.plane[dest]=tile
        check(np.array_equal(self.plane[dest],tile),'MAT1 new tile')
        self.tiles[key]=((x+1+n/2)/512.,(y+1+n/2)/512.,{(64,255):5,(64,127):7,(128,127):9}[n,a])
        return self.tiles[key]

def apply_mips(old,new,before,after,t,group,face):
    # Read the actual atlas layout, including the transposed Ginyu island.
    w,h=before.width,before.height
    check((w,h)==(after.width,after.height) and len(after.mips)==3,t)
    swap=int(t['transpose'])
    dx,dy=int(t['dx']),int(t['dy'])
    uv=group.uv.astype(float)*(w,h)
    if face and t['stem']=='BCGNY000':
        uv[uv[:,1]>512,1]-=h
    if swap:uv=uv[:,::-1]
    result=(uv+(dx,dy))/(2048,1024 if face else 2048)
    base=0
    for level in range(3):
        div=1<<level
        grid=512//div
        rows=grid//2 if face else grid
        off=np.array([dx,dy])//(div*4)
        l,t0=np.floor((uv.min(0)/div-.5)/4).astype(int)+off
        r,b=np.ceil((uv.max(0)/div+.5)/4).astype(int)+off
        l,t0,r,b=max(l,0),max(t0,0),min(r,grid),min(b,rows)
        idx=order(grid)[t0:b,l:r]
        if face:idx=(idx&(rows*rows-1))|((idx&(2*rows*rows))>>1)
        idx=idx+base
        wrap=[group.materials[0].textures[-1].wrap_s==0]*4
        def slab(s):
            orig=np.frombuffer(s.mips[level],np.uint8).reshape(-1,w//(4*div),16)
            if swap:orig=transpose_blocks(orig)
            return rect(orig,(l-off[0],t0-off[1],r-off[0],b-off[1]),wrap)
        check(np.array_equal(old[idx],slab(before)),(group.name,level,'original BC3 region'))
        alt=slab(after)
        check(np.array_equal(new[idx],old[idx]) or np.all((new[idx]==old[idx])|(new[idx]==alt)),(group.name,'BC3 overlap'))
        new[idx]=alt
        base+=grid*rows
    return result

def pair(src,rw):
    im=np.asarray(src.pixels())
    check(src.width in (rw,rw//2) and rw in (256,512),'ramp size')
    return im[src.height//2-1:src.height//2+1,np.minimum(np.arange(rw),src.width-1)]

def records(original,updated):
    out=bytearray()
    for target,(a,b) in enumerate(zip(original,updated)):
        check(len(a)==len(b) and not len(a)%4,'target size')
        changed=np.flatnonzero(np.frombuffer(a,'<u4')!=np.frombuffer(b,'<u4'))
        if not len(changed):continue
        # Merge a sequence of Z changes over the two identical XY words.
        # All attribute bytes are the actual post-MAT1 values. Four words
        # separate two distinct changed vertices with an unchanged one
        # between them. Never merge across that gap.
        splits=np.nonzero(np.diff(changed)>(16,1,3)[target])[0]+1
        starts=changed[np.r_[0,splits]]*4
        ends=(changed[np.r_[splits-1,len(changed)-1]]+1)*4
        for start,end in zip(starts.tolist(),ends.tolist()):
            out.extend(struct.pack('<III',target,start,end-start))
            out.extend(b[start:end])
    # Read using the same addressing rules as the loader.
    dst=[bytearray(x) for x in original]
    p=0
    while p<len(out):
        target,off,n=struct.unpack_from('<III',out,p)
        p+=12
        check(n>0 and not ((off|n)&3) and off+n<=len(dst[target]) and p+n<=len(out),'bad ALT1 range')
        dst[target][off:off+n]=out[p:p+n]
        p+=n
    check(p==len(out) and all(x==y for x,y in zip(dst,updated)),'ALT1 reconstruction')
    return bytes(out)
def section(base,m,rec,geom,alt,s0,s1,mirror,tables,face):
    stem=rec['name']+rec['code']
    data=base/'build/data'
    blob=mips(data,face,m)
    ntex=2752512 if face else 5505024
    old=np.frombuffer(blob,'u1',ntex).reshape(-1,16)
    new=old.copy()
    raw=np.frombuffer(blob,'<f4',offset=ntex).reshape(-1,3)
    parts=[]
    if face:
        with (data/'faces.bin').open('rb') as f:
            d=struct.unpack('<59I',f.read(236));f.seek(d[m])
            h=struct.unpack('<24I',f.read(96))
            rw,rh=512,h[6]
            f.seek(h[5],1)
            ramps=f.read(4*rw*rh); payload=bytearray(f.read(h[23]))
            cursor=off=0
            for e in range(1,9):
                nv,ni=h[5+2*e:7+2*e]
                if not nv:continue
                z=DRAMA_FACE.get(stem,e) if e==8 else e
                uv=np.frombuffer(payload,'<f4',3*nv,off+24*nv).reshape(nv,3)
                uv[:]=raw[cursor:cursor+nv];cursor+=nv
                mirror.patch(m,e,uv)
                idx=np.frombuffer(payload,'<u2',ni,off+40*nv)
                parts.append((e,geom[z],alt[z],idx,uv))
                off+=(40*nv+2*ni+15)&~15
            check(off==h[23] and cursor==len(raw),'FMP1 length')
    else:
        code=int(rec['code']);aid=int(rec['actor'])
        with (data.parent/'bvg5'/(f'form{aid}_{code}.bvg' if code else f'fighter{aid}.bvg')).open('rb') as f:
            tag,nv,ni,_,w,h,rw,rh=HEADER.unpack(f.read(HEADER.size))
            check(tag==b'BVG5' and nv==len(raw),'MIP1 length')
            f.seek(MAP.size+w*h,1)
            ramps=f.read(4*rw*rh)
            idx=np.frombuffer(f.read(ni*2),'<u2')
        payload=bytearray(raw.tobytes())
        uv=np.frombuffer(payload,'<f4').reshape(nv,3)
        mirror.patch(m,0,uv)
        parts.append((0,geom[255]+geom[0],alt[255]+alt[0],idx,uv))
    original=(blob[:ntex],ramps,bytes(payload))
    ramp=np.frombuffer(ramps,'u1').reshape(rh,rw,4)
    output=ramp.copy()
    used=set()
    jobs=[]
    active=0
    for e,gg,aa,idx,uv in parts:
        check(len(gg)==len(aa),(stem,e,'group count'))
        off=0
        for gi,(g,q) in enumerate(zip(gg,aa)):
            oldtex,newtex=g.texture_ids,q.texture_ids
            mode=g.materials[0].flags
            check(mode==q.materials[0].flags and len(oldtex)==len(newtex),(stem,e,gi,'material'))
            check(np.array_equal(g.triangles,q.triangles) and len(g.positions)==len(q.positions),(stem,e,gi,'geometry'))
            tri=g.triangles.ravel()
            dest=idx[off:off+len(tri)]
            di,first,inv=np.unique(dest,return_index=True,return_inverse=True)
            si=tri[first]
            check(np.array_equal(si[inv.ravel()],tri),(stem,e,gi,'group indexing'))
            off+=len(tri)
            x,y=s0[oldtex[-1]],s1[newtex[-1]]
            uv0=uv[di]
            if mode in materials.EYES:
                check(x.mips==y.mips and np.array_equal(g.uv,q.uv),(stem,e,gi,'eyes'))
                continue
            check(mode in (0x16308800,0x16308801,materials.MIRROR) and len(oldtex)==2,(stem,e,gi,'unknown'))
            marker=0
            if mode==materials.MIRROR:
                marker=5 if uv0[0,2]<6 else 7 if uv0[0,2]<8 else 9
                check(marker in (5,7,9),('mirror code',marker))
                center=(uv0[0,2]-marker)/8
                if x.mips!=y.mips:
                    u,v,marker=mirror.get(y,q.materials[0].textures[-1].wrap_s)
                    uv[di,:2]=[u,v]
            elif x.fmt==2:
                center=uv0[0,2]/16-1
                check(y.fmt==2 and q.materials[0].textures[-1].wrap_s==g.materials[0].textures[-1].wrap_s,(stem,e,gi,'albedo'))
                if x.mips!=y.mips or not np.array_equal(g.uv,q.uv):
                    layout=tables[m,e,gi]
                    check(int(layout['gid'],16)==x.gid,(stem,e,gi,'source GID'))
                    target=apply_mips(old,new,x,y,layout,q,face)
                    if np.array_equal(g.uv,q.uv):
                        check(np.allclose(uv0[:,:2],target[si],rtol=0,atol=2e-7),(stem,e,gi,'original UV'))
                    else:
                        check(m==15 and gi==2,(stem,e,gi,'unexpected UV adjustment'))
                        uv[di,:2]=target[si]
                    active+=1
            else:
                check(x.mips==y.mips and np.array_equal(g.uv,q.uv),(stem,e,gi,'linear albedo'))
                center=uv0[0,2]-2
            row=int(round(abs(float(center))*rh))
            check(0<row<rh and row%2==1 and np.all(uv0[:,2]==uv0[0,2]),(stem,e,gi,'row',row))
            source=s0[oldtex[0]]
            gradient=s1[newtex[0]]
            check(np.array_equal(ramp[row-1:row+1],pair(source,rw)),(stem,e,gi,'original ramp'))
            used.add(row)
            target=pair(gradient,rw)
            jobs.append((row,target,gradient.width,di,uv,marker,mode,x.fmt))
        check(off==len(idx),(stem,e,'index size'))
    assigned={}
    for row,target,width,di,uv,marker,mode,fmt in jobs:
        if row in assigned and not np.array_equal(assigned[row],target):
            # One original gradient can split into several new hues.
            row=next((k for k,t in assigned.items() if np.array_equal(t,target)),None)
            if row is None:
                row=next((k for k in range(1,rh,2) if k not in used and not ramp[k-1:k+1].any()),None)
                check(row is not None,(stem,'ramp capacity'))
                used.add(row)
        assigned[row]=target
        output[row-1:row+1]=target
        tone=row/rh*(-1 if width<rw else 1)
        if mode==materials.MIRROR:value=marker+8*tone
        elif fmt==2:value=16+16*tone
        else:value=2+tone
        check(value==np.float16(value) and (mode==materials.MIRROR or fmt!=2 or value>14),(stem,'UV tag',value))
        uv[di,2]=value
    for _,target,width,di,uv,marker,mode,fmt in jobs:
        v=float(uv[di[0],2])
        t=(v-marker)/8 if mode==materials.MIRROR else v/16-1 if fmt==2 else v-2
        y=int(abs(t)*rh)
        check(np.array_equal(output[y-1:y+1],target),(stem,'decoded row'))
    updated=(new.tobytes(),output.tobytes(),bytes(payload))
    return records(original,updated),active,len(jobs),original,updated

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--base',type=Path,default=ROOT)
    parser.add_argument('--out',type=Path,default=ROOT/'build/data/alt.bin')
    parser.add_argument('--manifest',type=Path,default=ROOT/'tests/alt.tsv')
    parser.add_argument('--only',type=int,nargs='+',help='validate a subset without writing')
    args=parser.parse_args()
    base=args.base
    directory=[0]*116
    chunks=bytearray(472)
    manifest=['index\ttarget\tbytes\tchanged\tbefore_sha256\tafter_sha256']
    allrows=rows(base,'models')
    check(len(allrows)==58,'model list')
    mirror=Mirror(base)
    layouts={}
    for table in ('actors_mips','faces_mips'):
        for r in rows(base,table):
            layouts[int(r['model']),int(r.get('expression',0)),int(r['group'])]=r
    cpk=Cpk(args.archive)
    count=0
    def add(idx,b,before,after):
        for k,(old,new) in enumerate(zip(before,after)):
            na=int(np.count_nonzero(np.frombuffer(old,'u1')!=np.frombuffer(new,'u1')))
            manifest.append(f'{idx}\t{k}\t{len(old)}\t{na}\t{hashlib.sha256(old).hexdigest()}\t{hashlib.sha256(new).hexdigest()}')
        if not b:return
        check(not directory[idx] and not len(b)%4,'payload alignment')
        directory[idx]=len(chunks)
        chunks.extend(struct.pack('<I',len(b)));chunks.extend(b)
    for m,r in enumerate(allrows):
        code=int(r['code'])
        if code>=10 or (args.only and m not in args.only):continue
        check(m==int(r['model']),'model order')
        g0,s0=nux(cpk,r['name'],code)
        g1,s1=nux(cpk,r['name'],code+10)
        if m==15:
            check(len(g1[255])==17,'Nappa alternate visor')
            g1[255]=[g for j,g in enumerate(g1[255]) if j not in (14,16)]
        sizes=[]
        for f in (0,1):
            buf,albedo,tones,before,after=section(base,m,r,g0,g1,s0,s1,mirror,layouts,f)
            add(2*m+f,buf,before,after)
            sizes.extend((len(buf),albedo,tones))
        print(m,r['name'],code+10,*sizes,flush=True)
        count+=1
    ref=records([mirror.original],[mirror.plane.tobytes()])
    add(114,ref,[mirror.original],[mirror.plane.tobytes()])
    struct.pack_into('<4s117I',chunks,0,b'ALT1',58,*directory)
    print('models',count,'MAT1 tiles',len(mirror.tiles),'MAT1 bytes',len(ref),'total',len(chunks),'deflate',len(zlib.compress(chunks,6)))
    if args.only:return
    check(count==35,'PAL variant count')
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_bytes(chunks)
    args.manifest.parent.mkdir(parents=True,exist_ok=True)
    args.manifest.write_bytes(('\n'.join(manifest)+'\n').encode('ascii'))
if __name__=='__main__':main()
