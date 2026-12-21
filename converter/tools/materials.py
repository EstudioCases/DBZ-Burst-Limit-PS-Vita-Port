"""Pack PAL NDXR environment/eye materials and idempotent replacement UV runs."""
from pathlib import Path
import argparse, csv, hashlib, struct
import numpy as np
from cpk import Cpk
from pack_fighters import ACTORS
from posebank import HEADER,MAP
from mesh import read_nux
from ntxr import surfaces
from faces import DRAMA_FACE, pack as skyline
from ubc_actor import bc3

ROOT=Path(__file__).resolve().parents[1]
MIRROR=0x16318800
EYES=(0x14048000,0x14048001)

def check(ok,why):
    if not ok: raise ValueError(why)

def streams(model,path,models,stem,faces,offsets):
    face={m.id:m.groups for m in models[1:]}
    with path.open('rb') as f:
        tag,nv,ni,nf,w,h,rw,rh=HEADER.unpack(f.read(HEADER.size))
        check(tag in (b'BVG3',b'BVG4') and w==h==2048,path)
        f.seek(MAP.size+w*h+rw*rh*4,1)
        idx=np.frombuffer(f.read(ni*2),'<u2')
        uv=np.frombuffer(f.read(nv*12),'<f4').reshape(nv,3)
    gs=models[0].groups+face[0]
    offset=0;original=[]
    for g in gs:
        original.append(offset+g.triangles.astype(int).ravel())
        offset+=len(g.positions)
    orig=np.concatenate(original)
    check(len(orig)==ni and nv in (offset,offset+4),path)
    remap=np.arange(nv)
    for k in range(offset,nv):
        check(stem.startswith('BCFRZ') and stem.endswith('2'),path)
        source,=np.unique(orig[idx==k]);remap[k]=source
    check(np.array_equal(orig,remap[idx]),path)
    yield 0,0,gs,idx,uv
    faces.seek(offsets[model])
    h=struct.unpack('<24I',faces.read(96))
    check(h[1]==ni and h[0]==sum(g.triangles.size for g in models[0].groups),stem)
    faces.seek(h[5]+2048*h[6],1)
    for i in range(1,9):
        j=DRAMA_FACE.get(stem,i) if i==8 else i
        nv,ni=h[5+2*i:7+2*i]
        check((j in face)==(nv!=0),(stem,i,j,nv))
        if not nv:continue
        raw=faces.read((40*nv+2*ni+15)&~15)
        uv=np.frombuffer(raw,'<f4',3*nv,24*nv).reshape(nv,3)
        idx=np.frombuffer(raw,'<u2',ni,40*nv)
        yield i,j,face[j],idx,uv
    check(faces.tell()==offsets[model+1],stem)

def gather(archive,table,data):
    pool={}; bounds={}; patches={}; sizes={}
    c=Cpk(archive)
    with table.open('r',encoding='ascii',newline='') as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    check(len(rows)==58,'model list')
    with (data/'faces.bin').open('rb') as faces:
        offsets=struct.unpack('<59I',faces.read(59*4))
        for model,r in enumerate(rows):
            aid=int(r['actor']);who=ACTORS[aid];code=int(r['code']);stem=who+r['code']
            check(model==int(r['model']) and r['name']==who,r)
            path=data/(f'form{aid}_{code}.bvg' if code else f'fighter{aid}.bvg')
            raw=c.read(f'PAC/CMN/CH/{who}/{stem}.NUX')
            models=read_nux(raw)
            ss={s.gid:s for s in surfaces(raw)}
            for e,face,gs,idx,uv in streams(model,path,models,stem,faces,offsets):
                size=model,e
                sizes[size]=len(uv)
                patches[size]=[]
                cursor=0
                used=np.zeros(len(uv),bool)
                for gi,g in enumerate(gs):
                    src=g.triangles.ravel()
                    dst=idx[cursor:cursor+len(src)];cursor+=len(src)
                    di,first,inv=np.unique(dst,return_index=True,return_inverse=True)
                    si=src[first]
                    check(not used[di].any() and np.array_equal(si[inv.ravel()],src),(stem,e,gi))
                    used[di]=True
                    flag=g.materials[0].flags
                    if flag not in EYES+(MIRROR,):continue
                    tex=ss[g.texture_ids[-1]]
                    sampler=g.materials[0].textures[-1]
                    mirror=flag==MIRROR
                    check(tex.fmt in (0,2) and tex.width==tex.height,(stem,e,gi))
                    check(sampler.wrap_s==sampler.wrap_t and sampler.wrap_s in (0,2),(stem,e,gi,sampler))
                    key=(mirror,tex.fmt,tex.width,sampler.wrap_s,hashlib.sha256(tex.mips[0]).digest())
                    pool.setdefault(key,tex)
                    l,t,r,b=bounds.get(key,(0,0,tex.width//4,tex.height//4))
                    uv0=g.uv[si].astype('f8')
                    if not mirror:
                        lo,hi=np.floor(uv0.min(0)*tex.width/4).astype(int),np.ceil(uv0.max(0)*tex.width/4).astype(int)
                        l,t=min(l,lo[0]),min(t,lo[1])
                        r,b=max(r,hi[0]),max(b,hi[1])
                    bounds[key]=tuple(map(int,(l,t,r,b)))
                    at=0
                    for end in list(np.flatnonzero(np.diff(di)!=1)+1)+[len(di)]:
                        patches[size].append((stem,face,gi,flag,tex.gid,key,int(di[at]),uv0[at:end],uv[di[at:end],2]))
                        at=end
                check(cursor==len(idx),(stem,e))
    return pool,bounds,patches,sizes

def sheet(pool,bounds,mirror):
    rects={k:(x-1,y-1,r+1,b+1) for k,(x,y,r,b) in bounds.items() if k[0]==mirror}
    placed=skyline(rects,512,512)
    check(placed is not None,('atlas capacity',mirror))
    plane=np.zeros((512,512,8),'u1')
    refs={}
    for k,(x,y) in placed.items():
        t=pool[k]
        _,fmt,w,wrap,_=k
        l,top,r,b=rects[k]
        # All original 16318800 alphas are uniform and exactly 127 or 255.
        # Every BC3 colour block already has BC1's four-colour ordering.
        alpha=np.asarray(t.pixels())[:,:,3]
        a=int(alpha[0,0])
        if mirror or fmt:
            check(a in (127,255) and np.all(alpha==a),(t.gid,a))
        if fmt:
            original=np.frombuffer(t.mips[0],'u1').reshape(w//4,w//4,16)
            ends=original.view('<u2')
            check(np.all(ends[:,:,4]>ends[:,:,5]),('BC3 is not BC1 compatible',t.gid))
        else:
            original=np.frombuffer(t.mips[0],'u1').reshape(w//4,w//4,8)
        if wrap==0:
            slab=original[np.arange(top,b)[:,None]%(w//4),np.arange(l,r)%(w//4),-8:]
        else:
            # Duplicate selectors at clamped edges, preserving RGB endpoints.
            if fmt:
                slab=bc3(t,rects[k])[:,:,8:]
            else:
                check((l,top,r,b)==(-1,-1,w//4+1,w//4+1),'clamp bounds')
                slab=np.pad(original,((1,1),(1,1),(0,0)),mode='edge')
                for j,i in np.argwhere((np.arange(slab.shape[0])[:,None]%(slab.shape[0]-1)==0)|
                                      (np.arange(slab.shape[1])%(slab.shape[1]-1)==0)):
                    old=int.from_bytes(slab[j,i,4:].tobytes(),'little')
                    new=0
                    for p in range(16):
                        sx=0 if i==0 else 3 if i==slab.shape[1]-1 else p%4
                        sy=0 if j==0 else 3 if j==slab.shape[0]-1 else p//4
                        new|=((old>>(2*(4*sy+sx)))&3)<<(2*p)
                    slab[j,i,4:]=np.frombuffer(new.to_bytes(4,'little'),'u1')
        plane[y:y+b-top,x:x+r-l]=slab
        refs[k]=(4*(x-l),4*(y-top),a)
    bits=np.arange(512,dtype=np.uint32)
    spread=sum(((bits>>i)&1)<<(2*i) for i in range(9))
    order=spread[:,None]|(spread[None,:]<<1)
    swizzled=np.empty((512*512,8),np.uint8)
    swizzled[order]=plane
    for k,(x,y,a) in refs.items():
        t=pool[k];s=t.width//4;x//=4;y//=4
        rgb=np.frombuffer(t.mips[0],'u1').reshape(s,s,-1)[:,:,-8:]
        check(np.array_equal(swizzled[order[y:y+s,x:x+s]],rgb),('swizzle',t.gid))
    return swizzled.tobytes(),refs

def export(results,header,report,out):
    pool,bounds,patches,sizes=results
    refl,refs=sheet(pool,bounds,True)
    eye,er=sheet(pool,bounds,False)
    refs.update(er)
    regions=[];index=[];tsv=[];blob=bytearray()
    err=0.
    for model in range(58):
        for e in range(9):
            size=model,e
            pieces=patches.get(size,[])
            vertex_count=sizes.get(size,0)
            index.append((vertex_count,len(regions),len(pieces)))
            mask=np.zeros(vertex_count,'u1')
            for stem,face,gi,flag,gid,key,first,st,z in pieces:
                x,y,a=refs[key]
                mirror,fmt,w,wrap,_=key
                check(first+len(st)<=vertex_count and not mask[first:first+len(st)].any(),size)
                mask[first:first+len(st)]=1
                uv=np.empty((len(st),3),'<f4')
                if mirror:
                    marker={(256,255):5,(256,127):7,(512,127):9}[w,a]
                    ramp=z-2 if fmt==0 else z
                    check(np.max(np.abs(ramp))<.125,'ramp coordinate')
                    uv[:,:2]=((x+w/2)/2048,(y+w/2)/2048)
                    uv[:,2]=marker+8*ramp
                    check(np.array_equal((uv[:,2]-marker)/8,ramp),('ramp precision',size))
                    check(np.array_equal(uv[:,2].astype('f2').astype('f4'),uv[:,2]),('half precision',size))
                else:
                    marker=12+(flag&1)
                    uv[:,:2]=(st*w+[x,y])/2048
                    uv[:,2]=marker
                    err=max(err,float(np.max(np.abs(uv[:,:2].astype('f8')*2048-[x,y]-st*w))))
                    check(uv[:,:2].min()>0 and uv[:,:2].max()<1,('eye address',size))
                offset=len(blob)//12
                regions.append((first,len(st),offset,marker,w))
                tsv.append([model,stem,e,face,gi,'%08X'%flag,'%08X'%gid,first,len(st),offset,marker,
                            2 if mirror else 3,w,x,y,wrap,a if mirror else '-'])
                blob.extend(uv.tobytes())
    check(err<=.000125,('eye error',err))
    for p in (out,report,header): p.parent.mkdir(parents=True,exist_ok=True)
    tag=hashlib.sha256(blob+refl+eye).digest()[:4]
    out.write_bytes(b'MAT1'+tag+blob+refl+eye)
    with report.open('w',newline='',encoding='ascii') as f:
        csvw=csv.writer(f,delimiter='\t')
        csvw.writerow('model stem expression face group shader gid first count source marker unit size originX originY wrap alpha'.split())
        csvw.writerows(tsv)
    with header.open('w',encoding='ascii') as h:
        h.write('/* Generated by tools/materials.py. Positions below count vertices. */\n')
        h.write('#define MAT_UV_COUNT %du\n#define MAT_GENERATION 0x%08Xu\n'%(len(blob)//12,int.from_bytes(tag,'little')))
        h.write('static const struct { unsigned short nv,run,n; } mat_index[58][9]={\n')
        for i in range(58):
            h.write('    {'+','.join('{%d,%d,%d}'%r for r in index[i*9:i*9+9])+'},\n')
        h.write('};\nstatic const struct { unsigned short at,n,src,marker,size; } mat_runs[]={\n')
        check(all(min(r)>=0 and max(r)<65536 for r in regions),'ushort')
        for reg in regions:
            h.write('    {%d,%d,%d,%d,%d},\n'%reg)
        h.write('};\n')
    print(len(sizes),'planes;',len(regions),'runs;',len(blob)//12,'patched vertices;',out.stat().st_size,
          'bytes; max eye error:',err,'texels')
    print('Original full RGB blocks verified for',len(refs),'images incl. distinct addressing modes.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--data',type=Path,default=ROOT/'build/data')
    p.add_argument('--models',type=Path,default=ROOT/'tests/models.tsv')
    p.add_argument('--header',type=Path,default=ROOT/'vita/material_ranges.h')
    p.add_argument('--report',type=Path,default=ROOT/'tests/materials.tsv')
    p.add_argument('--out',type=Path,default=ROOT/'build/data/materials.bin')
    a=p.parse_args()
    export(gather(a.cpk,a.models,a.data),a.header,a.report,a.out)
