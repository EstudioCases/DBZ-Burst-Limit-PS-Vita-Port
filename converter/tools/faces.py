"""Pack PAL NDXR expression meshes relative to three rigid Face00 vertices."""
import argparse, csv, struct
from pathlib import Path
import numpy as np
from mesh import read_nux
from ntxr import surfaces
from cpk import Cpk
from ubc_actor import bc3
from pack_fighters import ACTORS
ROOT=Path(__file__).resolve().parents[1]
def require(test,why):
    if not test:raise ValueError(why)
def basis(g):
    xyz=np.concatenate([q.positions for q in g]).astype('f8')
    d=np.sum((xyz[:,None]-xyz[None])**2,axis=2)
    a,b=np.unravel_index(d.argmax(),d.shape)
    x=xyz[b]-xyz[a]
    x/=np.linalg.norm(x)
    cross=np.cross(x,xyz-xyz[a])
    c=np.sum(cross**2,axis=1).argmax()
    z=cross[c]/np.linalg.norm(cross[c])
    y=np.cross(z,x)
    axes=np.stack((x,y,z),axis=1)
    require(np.max(np.abs(axes.T@axes-np.eye(3)))<1e-5,'degenerate frame')
    return np.array([a,b,c]),xyz[a],axes

def pack(rects,width,height):
    placed={}
    wall=np.zeros(width,'i4')
    for key in sorted(rects,key=lambda k: -rects[k][3]+rects[k][1]):
        l,t,r,b=rects[key]
        w,h=r-l,b-t
        if w>width or h>height:return
        cols=np.lib.stride_tricks.sliding_window_view(wall,w)
        ys=np.max(cols,axis=1)
        x=int(ys.argmin());y=int(ys[x])
        if y+h>height:return
        placed[key]=(x,y)
        wall[x:x+w]=y+h
    return placed

def islands(groups,s,kind,side):
    tiles={}
    refs=[]
    for group in groups:
        t=s[group.texture_ids[-1]]
        if t.fmt!=kind:continue
        pixel=group.uv.astype('f8')*(t.width,t.height)
        pts=pixel[group.triangles]
        ids=np.floor(pts.mean(1)/side).astype('i4') if side<4096 else np.zeros((len(pts),2),'i4')
        unique,keys=np.unique(ids,axis=0,return_inverse=True)
        for i,(ix,iy) in enumerate(unique):
            k=t.gid,int(ix),int(iy)
            tiles.setdefault(k,[]).append(pts[keys==i].reshape(-1,2))
        refs.append((id(group),[(t.gid,int(x),int(y))for x,y in ids]))
    rects={}
    for k,pts in tiles.items():
        uv=np.concatenate(pts)
        x,y=np.floor(uv.min(0)-.5).astype('i4')-1
        r,b=np.floor(uv.max(0)-.5).astype('i4')+3
        rects[k]=tuple(map(int,(x//4,y//4,(r+3)//4,(b+3)//4) if kind==2 else (x,y,r,b)))
    return rects,dict(refs)

def layout(groups,s,kind,width,height):
    for side in ([4096,1024,512,256,192,128] if kind==2 else [4096,512,256,192,128,64]):
        rects,refs=islands(groups,s,kind,side)
        rotated={k: (t,l,b,r) if kind==0 and r-l>width else (l,t,r,b) for k,(l,t,r,b) in rects.items()}
        where=pack(rotated,width,height)
        if where is not None:return rects,where,refs
    raise ValueError(f'No room {kind} {width} {height}')

def atlases(groups,s):
    refs={}; shifts={}; yvals={}
    width=512
    planes=[np.zeros((2,width,4),'u1')]
    for g in groups:
        tids=g.texture_ids
        if len(tids)==1:continue
        k=tids[0]
        if k not in yvals:
            t=s[k];mid=t.height//2
            require(t.width in (256,512),'ramp')
            p=np.asarray(t.pixels())
            planes.append(p[mid-1:mid+1,np.minimum(np.arange(width),t.width-1)])
            yvals[k]=(2*len(planes)-1)*(-1 if t.width<512 else 1)
    pad=len(planes)*2
    rects,where,links=layout(groups,s,0,512,2048-pad)
    refs.update(links)
    height=max([y+(rects[k][2]-rects[k][0] if rects[k][2]-rects[k][0]>width else rects[k][3]-rects[k][1])+pad for k,(x,y) in where.items()]+[pad])
    height=1<<(int(height)-1).bit_length()
    ramp=np.zeros((height,width,4),'u1')
    ramp[:pad]=np.concatenate(planes)
    sources={k[0]:np.asarray(s[k[0]].pixels())for k in rects}
    for k,(x,y) in where.items():
        refs['rot',k]=rects[k][2]-rects[k][0]>width
        y+=pad
        l,t,r,b=rects[k];src=sources[k[0]]
        pixels=src[np.clip(np.arange(t,b),0,len(src)-1)[:,None],np.clip(np.arange(l,r),0,src.shape[1]-1)]
        if r-l>width:
            pixels=pixels.transpose(1,0,2)
            shifts[k]=(y-l,x-t)
        else:shifts[k]=(x-l,y-t)
        ramp[y:y+len(pixels),x:x+pixels.shape[1]]=pixels
    try:
        rects,where,links=layout(groups,s,2,512,256)
    except ValueError:
        rects,where,links=layout(groups,s,2,512,512)
    refs.update(links)
    blocks=np.zeros((512,512,16),'u1')
    for k,(x,y) in where.items():
        l,t,r,b=rects[k]
        blocks[y:y+b-t,x:x+r-l]=bc3(s[k[0]],rects[k])
        shifts[k]=(4*(x-l),4*(y-t))
    # Keep a 2048-square descriptor. Only store and upload nonzero Morton tiles.
    from ubc_actor import morton
    raw=morton(blocks)
    encoded=bytearray()
    for i in range(0,len(raw),4096):
        part=raw[i:i+4096]
        if part.count(0)!=4096:
            encoded.extend(struct.pack('<I',i))
            encoded.extend(part)
    return refs,shifts,yvals,bytes(encoded),ramp

def mesh(m,s,origin,axes,atlas):
    refs,shifts,yvals,_,ramp=atlas
    data=[];idx=[];keyed={}
    for g in m.groups:
        gid=g.texture_ids[-1];t=s[gid]
        z=yvals[g.texture_ids[0]] if len(g.texture_ids)>1 else 1
        y=z/len(ramp)+(2 if t.fmt==0 else 0)
        size=(512,len(ramp)) if t.fmt==0 else (2048,2048)
        xyz=(g.positions-origin)@axes
        normal=g.normals@axes
        uv=g.uv.astype('f8')*(t.width,t.height)
        for tri,k in zip(g.triangles,refs[id(g)]):
            for i in tri:
                key=(id(g),i,k)
                if key not in keyed:
                    keyed[key]=len(data)
                    a=(uv[i]+shifts[k])
                    if t.fmt==0 and refs[('rot',k)]:a=a[::-1]
                    a=a/size
                    data.append((*xyz[i],*normal[i],*a,y,int(g.colors[i,3])))
                idx.append(keyed[key])
    n=len(data);ni=len(idx)
    require(0<n<=2048 and 0<ni<=6144,(n,ni))
    attrs=np.array(data,'<f4')
    stream=attrs[:,:6].tobytes()+attrs[:,6:9].tobytes()+attrs[:,9].astype('<u4').tobytes()+np.asarray(idx,'<u2').tobytes()
    return n,ni,stream+bytes((-len(stream))%16)

# In these NUX models Face08 is absent. Use the eighth GPU slot to
# store the extra expression referenced in the story BSK unchanged.
DRAMA_FACE={'BCFRZ003':11,'BCPIC000':10,'BCTSH000':10,'BCGHM022':11,'BCCEL002':13}

def one(data,code):
    models=read_nux(data)
    s={t.gid:t for t in surfaces(data)}
    body=models[0].groups
    ni=sum(g.triangles.size for g in body)
    nv=sum(len(g.positions) for g in body)
    base=next(m for m in models[1:] if m.id==0)
    pts,origin,axes=basis(base.groups)
    others={m.id:m for m in models[1:] if 0<m.id<=8}
    if code in DRAMA_FACE:
        require(8 not in others,(code,'Face08 occupied'))
        others[8]=next(m for m in models[1:] if m.id==DRAMA_FACE[code])
    groups=[g for m in others.values() for g in m.groups]
    atlas=atlases(groups,s)
    packed,ramp=atlas[-2:]
    info=[ni,ni+sum(g.triangles.size for g in base.groups),*(nv+pts),len(packed),len(ramp)]
    body=bytearray()
    for i in range(1,9):
        if i not in others:
            info.extend((0,0));continue
        n,k,stream=mesh(others[i],s,origin,axes,atlas)
        info.extend((n,k));body.extend(stream)
    info.extend((len(body),))
    require(len(info)==24 and len(body)<=655360,info)
    require(len(body)<=448*1024 and max(info[7:23:2])<=1200,info)
    require(not any(struct.unpack_from('<I',packed,p)[0] & 0x100000
                    for p in range(0,len(packed),4100)),(code,'lower texture half'))
    print(code,len(packed),len(ramp),len(body),info[2:5],flush=True)
    return struct.pack('<24I',*info)+packed+ramp.tobytes()+bytes(body)

def build(cpk,rows,out):
    offsets=[59*4]
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('wb') as file:
        file.write(bytes(offsets[0]))
        for row in rows:
            actor=row['name']
            stem=actor+row['code']
            require(int(row['model'])==len(offsets)-1,stem)
            raw=cpk.read(f'PAC/CMN/CH/{actor}/{stem}.NUX')
            file.write(one(raw,stem))
            offsets.append(file.tell())
        require(len(offsets)==59,'incomplete file')
        file.seek(0)
        file.write(struct.pack('<59I',*offsets))
    print(offsets[-1],'bytes')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('archive',type=Path)
    p.add_argument('--table',type=Path,default=ROOT/'tests/models.tsv')
    p.add_argument('--out',type=Path,default=ROOT/'build/data/faces.bin')
    a=p.parse_args()
    with a.table.open('r',encoding='ascii') as f:
        build(Cpk(a.archive),csv.DictReader(f,delimiter='\t'),a.out)
