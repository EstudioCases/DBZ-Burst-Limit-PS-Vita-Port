"""Convert the PAL NUX stage groups to native GXM triangle streams."""
import argparse, csv, struct, math, functools
from pathlib import Path
import numpy as np
from cpk import Cpk
from mesh import read_nux
from ntxr import surfaces
from venues import stages

ROOT=Path(__file__).resolve().parents[1]
def check(cond,arg):
    if not cond: raise ValueError(arg)

@functools.lru_cache(maxsize=256)
def morton(w,h):
    check(not (w&(w-1) or h&(h-1)),(w,h))
    bits=min(w,h).bit_length()-1
    def column(d,s):
        x=np.arange(d,dtype='i4')
        return ((x>>bits)<<(bits*2))+sum(((x>>i)&1)<<(2*i+s) for i in range(bits))
    idx=(column(h,0)[:,None]+column(w,1)[None,:]).ravel()
    check(np.array_equal(np.sort(idx),np.arange(w*h)),(w,h))
    return idx

def rcl212(t):
    return t.width==2048 and t.height==640 and t.fmt==0

def texture(t):
    check(t.fmt in (0,2),t.gid)
    out=bytearray()
    bpp=8 if not t.fmt else 16
    for level,raw in enumerate(t.mips):
        w,h=t.level_size(level)
        # BBRCLC cloud bank 10002103 is 2048x640. Its second UV stream
        # spans -1..1 and wraps both ways. Preserve every BC block, extend
        # each level periodically on both sides of V=0, centred on row w/2.
        src=np.frombuffer(raw,'u1').reshape(-1,bpp)
        if rcl212(t):
            check(len(t.mips)==4 and w%8==h%4==0,t.gid)
            rows=(np.arange(w//4)-w//8)%(h//4)
            src=src.reshape(h//4,w//4,bpp)[rows].reshape(-1,bpp)
            check(src.reshape(w//4,w//4,bpp)[w//8:w//8+h//4].tobytes()==raw,t.gid)
            h=w
        order=morton(max(1,w//4),max(1,h//4))
        dst=np.empty_like(src)
        dst[order]=src
        check(np.array_equal(dst[order],src),t.gid)
        out.extend(dst.tobytes())
    return bytes(out)

def cells(g,opaque):
    # Stable ordering by horizontal sector only for solid surfaces.
    p=g.positions.astype('f4',copy=False)
    t=g.triangles.astype('i4')
    check(t.max()<len(p) and t.min()>=0 and len(p)<65536,len(p))
    if len(t)>=768 and opaque:
        middle=p[t].mean(axis=1)
        # Keep adjacent triangles together within an angular sector.
        order=np.argsort(np.floor(np.arctan2(middle[:,0],middle[:,2])*16/np.pi),kind='stable')
        t=t[order]
    block=512 if len(t)>=768 else len(t)
    for n in range(0,len(t),block):
        part=t[n:n+block]
        q=p[part.ravel()]
        lo=q.min(0);hi=q.max(0)
        yield part.astype('<u2'),np.r_[.5*(lo+hi),.5*(hi-lo)+.03125]

def build(stage_id,data,*,sky=False):
    name,yaw=stages[stage_id]
    models=read_nux(data)
    groups=(models[1].groups if name=='BBNMCA' else [])+list(models[0].groups)
    if sky:
        # 8214CC04, 8214CF8C, 8214D37C, 8214D47C, 8214D57C.
        # The tunnel (model 30) is active only during the SPX handoff.
        name=name[:-1]+'C'
        want=(10,0) if name in ('BBCEMC','BBLNDC','BBNMHC','BBPLNC','BBPLMC') else (0,)
        layers={m.id:m.groups for m in models}
        groups=[g for k in want for g in layers[k]]
    textures={s.gid:s for s in surfaces(data)}
    use=sorted(set(k for g in groups for k in g.texture_ids))
    tex=[];mesh=[];bounds=[]
    body=bytearray()
    def append(blob):
        body.extend(bytes((-len(body))%16))
        off=len(body)
        body.extend(blob)
        return off
    for key in use:
        t=textures[key];buf=texture(t)
        height=t.width if rcl212(t) else t.height
        tex.append(struct.pack('<6I',t.width,height,t.fmt,len(t.mips),append(buf),len(buf)))
    total_nv=total_ni=0
    for g in groups:
        nv=len(g.positions);ni=g.triangles.size
        check(nv and ni and len(g.materials)==1 and len(g.texture_ids) in (1,2),g.name)
        m=g.materials[0]
        check(np.all(np.isfinite(g.positions)),g.name)
        uv=np.nan_to_num(g.uvs,nan=0,posinf=0,neginf=0)
        vert=np.empty((nv,8),'<f4')
        vert[:,:3]=g.positions
        vert[:,3:5]=uv[:,0];vert[:,5:7]=uv[:,-1]
        for layer,key in enumerate(g.texture_ids):
            if rcl212(textures[key]):
                check(sky and name=='BBRCLC' and layer==1 and m.flags==0x18000000,g.name)
                check(abs(uv[:,1,1]).max()<=1,g.name)
                vert[:,6]=uv[:,1,1]*(640./2048.)+.5
        vert.view('u1')[:,28:32]=g.colors
        i0=use.index(g.texture_ids[0]);i1=use.index(g.texture_ids[-1])
        # SOLID/alpha-test/alpha-blend/additive. Texture addressing is part
        # of the descriptor, not the vertex UV. Do not clamp tiled terrain.
        mode=0 if m.src_blend==0 else 1 if m.src_blend==1 else 3 if m.dst_blend==2 else 2
        check(m.src_blend in (0,1,5),m.flags)
        wrap=sum(int(s.wrap_s==2 or s.wrap_t==2)<<i for i,s in enumerate(m.textures))
        start=len(bounds);idx=bytearray()
        for part,box in cells(g,mode<2):
            bounds.append(struct.pack('<6fII',*box,len(idx)//2,part.size))
            idx.extend(part.tobytes())
        check(len(idx)==2*ni,g.name)
        mesh.append(struct.pack('<12I',append(vert.tobytes()),append(idx),nv,ni,i0,i1,mode,wrap,
                                start,len(bounds)-start,m.flags,m.cull))
        total_nv+=nv;total_ni+=ni
    ntex=len(tex);ng=len(mesh);nb=len(bounds)
    check(ntex<=64 and ng<=64 and nb<=512,(name,ntex,ng,nb))
    meta=b''.join(tex+mesh+bounds)
    meta+=bytes((-len(meta))%16)
    co=math.cos(math.radians(yaw));si=math.sin(math.radians(yaw))
    header=struct.pack('<4s7I2f2I',b'BGV1',stage_id,ntex,ng,nb,len(meta),len(body),total_ni,co,si,total_nv,0)
    return header+meta+body,(stage_id,name,yaw,ntex,ng,nb,total_nv,total_ni//3,len(body))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--cached',type=Path)
    p.add_argument('--data',type=Path,default=ROOT/'build/data')
    p.add_argument('--report',type=Path,default=ROOT/'tests/stages.tsv')
    p.add_argument('--header',type=Path,default=ROOT/'vita/world_size.h')
    args=p.parse_args()
    archive=None if args.cached else Cpk(args.cpk)
    rows=[]
    for i,(name,yaw) in enumerate(stages):
        data=(args.cached/(name+'.NUX')).read_bytes() if args.cached else archive.read(f'PAC/CMN/BG/{name}/{name}.NUX')
        blob,row=build(i,data)
        dest=args.data/f'bg{i}.gxm'
        temp=dest.with_suffix('.tmp')
        temp.write_bytes(blob);temp.replace(dest)
        print(*row,flush=True)
        rows.append(row)
    with args.report.open('w',encoding='utf8',newline='') as f:
        out=csv.writer(f,delimiter='\t',lineterminator='\n')
        out.writerow('id name yaw textures groups cells vertices triangles GPU_bytes'.split())
        out.writerows(rows)
    peak=max(r[-1] for r in rows)
    args.header.write_text('/* From tools/world.py */\n#define BL_WORLD_BYTES %uu\n'%peak,encoding='ascii')
    print('stages',len(rows),'groups',sum(r[4] for r in rows),'triangles',sum(r[7] for r in rows),'max',peak)
if __name__=='__main__':main()
