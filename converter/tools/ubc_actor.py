"""Build BVG2 from a PAL BLM1 and its corresponding BVG1."""
import argparse
from itertools import permutations
from pathlib import Path
import numpy as np
from PIL import Image

if __package__:
    from .batch import parse, textures, GROUP, HEADER, require
    from .cpk import Cpk
    from .ntxr import surfaces
else:
    from batch import parse, textures, GROUP, HEADER, require
    from cpk import Cpk
    from ntxr import surfaces


def replicate(raw, xedge, yedge):
    """Repeat one BC3 edge in both selector fields, leaving endpoints alone."""
    a = int.from_bytes(raw[2:8], "little")
    c = int.from_bytes(raw[12:16], "little")
    alpha = rgb = 0
    for i in range(16):
        x = i%4 if xedge is None else xedge
        y = i//4 if yedge is None else yedge
        p = y*4+x
        alpha |= ((a >> (3*p)) & 7) << (3*i)
        rgb |= ((c >> (2*p)) & 3) << (2*i)
    return raw[:2]+alpha.to_bytes(6,"little")+raw[8:12]+rgb.to_bytes(4,"little")


def bc3(tex, box):
    x,y,r,b = box
    cols,rows = tex.width//4,tex.height//4
    require(tex.width%4==tex.height%4==0 and tex.fmt==2, "Bad DXT5 geometry")
    src = np.frombuffer(tex.mips[0],np.uint8).reshape(rows,cols,16)
    u,v = np.arange(x,r),np.arange(y,b)
    out = src[np.clip(v,0,rows-1)[:,None],np.clip(u,0,cols-1)]
    for j,i in np.argwhere(((v<0)|(v>=rows))[:,None] | (u<0) | (u>=cols)):
        xe = 0 if u[i]<0 else 3 if u[i]>=cols else None
        ye = 0 if v[j]<0 else 3 if v[j]>=rows else None
        out[j,i] = np.frombuffer(replicate(bytes(out[j,i]),xe,ye),np.uint8)
    return out


def layout(tiles, sheets):
    dims = {k:(r-x,b-y) for k,(x,y,r,b) in tiles.items()}
    for keys in permutations(sorted(dims,key=lambda k:-dims[k][1])):
        out = {}
        for k in keys:
            w,h = dims[k]
            fits = []
            for x in [0]+[r for l,t,r,b in out.values()]:
                if x+w<=512:
                    y = max((b for l,t,r,b in out.values() if l<x+w and r>x),default=0)
                    if y+h<=512:
                        fits.append((y,x))
            if not fits:
                break
            y,x=min(fits)
            out[k]=(x,y,x+w,y+h)
        else:
            # Even tiny half-float coordinates must survive the additive
            # offset before dividing by 2048. Change placement if needed.
            for gid,(l,t,r,b) in out.items():
                x,y = tiles[gid][:2]
                uv = np.concatenate(sheets[gid]) + (4*(l-x),4*(t-y))
                if not np.array_equal(uv.astype('<f4'),uv):
                    break
            else:
                return out
    return None


def morton(image):
    bits = np.arange(512,dtype=np.uint32)
    spread = sum(((bits>>i)&1)<<(2*i) for i in range(9))
    order = spread[:,None] | (spread[None,:]<<1)
    swizzled = np.empty((512*512,16),np.uint8)
    swizzled[order] = image
    return swizzled.tobytes()


def convert(nux, blm, ref, dest):
    raw,maps,groups,poses,_ = parse(memoryview(Path(blm).read_bytes()))
    source = textures(raw)
    compressed = {s.gid:s for s in surfaces(nux) if s.gid in maps}
    data = memoryview(Path(ref).read_bytes())
    magic,nv,ni,nf,aw,ah,rw,rh = HEADER.unpack_from(data)
    require(magic==b'BVG1' and rw in (256,512) and nf==len(poses) and
            nv==sum(len(s) for _,s,_ in groups) and ni==sum(len(i) for _,_,i in groups),
            "Wrong BVG1 actor")
    start = HEADER.size+aw*ah*4
    oldramp = np.frombuffer(data,np.uint8,rh*rw*4,start).reshape(rh,rw,4)
    start += rh*rw*4
    end = start+2*ni
    indices = np.frombuffer(data,"<u2",ni,start)
    olduv = np.frombuffer(data,"<f4",nv*3,end).reshape(nv,3)
    attrs = np.empty_like(olduv)
    require(end+12*nv*(nf+1)==len(data),"Bad BVG1 length")
    sheets,groups_uv = {},[]
    extra = []
    remapped = indices.copy()
    off = base = 0
    for header,s,idx in groups:
        count,nind,gid,gradient,ntex = GROUP.unpack(header)
        require(np.array_equal(indices[off:off+nind],idx+base),"Index order mismatch")
        t = compressed[gid]
        uv = s['bind'][:,6:].astype("<f2").astype(np.float64)*(t.width,t.height)
        row = int(olduv[base,2]*rh)
        require(0<row<rh and row%2==1,"Invalid gradient centre")
        selected = oldramp[row-1:row+1]
        if ntex==2:
            ramp=source[gradient]
            mid=len(ramp)//2
            require(np.array_equal(selected,ramp[mid-1:mid+1,np.minimum(np.arange(rw),ramp.shape[1]-1)]),
                    "Ramp mismatch")
            if ramp.shape[1]<rw:
                # A negative V encodes a half-width gradient for mesh_f.cg.
                require(ramp.shape[1]*2==rw and t.fmt==2, "Unexpected partial ramp")
                row=-row
        else:
            require(not np.any(selected[:,:,:3]),"Expected a passthrough ramp")
        # The BC1 eye atlas in FRZ002 spans 760x276 texels in clamp
        # space. Move each end triangle to its own clamped island. Keep
        # the same triangle order and duplicate just its two shared corners.
        def island(key,coords,destination):
            groups_uv.append((key,coords,row,destination))
            sheets.setdefault(key,[]).append(coords)
        if gid == 268505885 and t.fmt == 0:
            corners = idx.astype(np.int32).reshape(-1,3)
            edge = np.flatnonzero(uv[corners,1].min(axis=1)<80)
            require(count==11 and len(corners)==9 and len(edge)==1, "Unknown FRZ002 eye")
            tri = corners[edge[0]]
            body = np.unique(np.delete(corners,edge[0],axis=0))
            require(len(body)==10, "Unknown FRZ002 eye strip")
            corners_out = tri+base
            for j in range(3):
                if tri[j] in body:
                    corners_out[j] = nv+len(extra)
                    extra.append(base+tri[j])
            remapped[off+3*edge[0]:off+3*edge[0]+3] = corners_out
            island(gid,uv[body],base+body)
            edge_id = -1-base
            source[edge_id] = source[gid]
            compressed[edge_id] = t
            island(edge_id,uv[tri],corners_out)
        else:
            island(gid,uv,slice(base,base+count))
        base += count
        off += nind

    if extra:
        origin = np.r_[np.arange(nv),extra]
        require(len(extra)==4 and np.array_equal(origin[remapped],indices),
                "Changed original triangle or winding")
        attrs = np.empty((nv+len(extra),3),dtype='<f4')

    def bounds(pad):
        full,small = {},{}
        for gid,parts in sheets.items():
            uv = np.concatenate(parts)
            x,y = np.floor(uv.min(0)-.5).astype(np.int32)-pad
            r,b = np.floor(uv.max(0)-.5).astype(np.int32)+2+pad
            if compressed[gid].fmt==2:
                full[gid] = tuple(map(int,(x//4,y//4,(r+3)//4,(b+3)//4)))
            else:
                small[gid] = tuple(map(int,(x,y,r,b)))
        return full,small

    for pad in (2,1,0):
        full,small = bounds(pad)
        placements = layout(full,sheets)
        if placements is not None:
            break
    require(placements is not None, "Actor does not fit UBC3")
    blocks = np.zeros((512,512,16),np.uint8)
    coords = {}
    for gid,(l,t,r,b) in placements.items():
        box = full[gid]
        blocks[t:b,l:r] = bc3(compressed[gid],box)
        coords[gid] = (4*(l-box[0]),4*(t-box[1]))
    # Preserve the three-colour BC1 midpoint exactly instead of treating
    # index 2 as a four-colour BC3 interpolant. Keep the original gradient width.
    height = rh
    tails = {}
    for gid,(x,y,r,b) in small.items():
        image = source[gid]
        ix = np.clip(np.arange(x,r),0,image.shape[1]-1)
        iy = np.clip(np.arange(y,b),0,image.shape[0]-1)
        rect = image[iy[:,None],ix]
        swap = rect.shape[1]>rw
        if swap:
            rect = rect.transpose(1,0,2)
        require(rect.shape[1]<=rw,"Wide secondary albedo")
        tails[gid] = (height,rect,swap)
        height += len(rect)
    height = 1 << (height-1).bit_length()
    require(height*rw<=262144,"Secondary atlas exceeds one MiB")
    aux = np.zeros((height,rw,4),np.uint8)
    aux[:rh] = oldramp
    for y,rect,swap in tails.values():
        aux[y:y+len(rect),:rect.shape[1]] = rect
    for gid,uv,row,base in groups_uv:
        if gid in full:
            attrs[base,:2] = (uv+coords[gid])/2048.
            attrs[base,2] = row/height
        else:
            y,rect,swap=tails[gid]
            local = uv-small[gid][:2]
            if swap:
                local = local[:,::-1]
            attrs[base,:2] = (local+(0,y))/(rw,height)
            attrs[base,2] = 2+row/height

    # Decode the unmodified BC3 rectangles and every clamped border before
    # committing. This also catches a mismatch between the PAL NUX and BLM1.
    decoded = np.asarray(Image.frombytes("RGBA",(2048,2048),blocks.tobytes(),"bcn",(3,"DXT5")))
    for gid,(l,t,r,b) in placements.items():
        x0,y0,x1,y1 = full[gid]
        original = source[gid]
        xs = np.clip(np.arange(4*x0,4*x1),0,original.shape[1]-1)
        ys = np.clip(np.arange(4*y0,4*y1),0,original.shape[0]-1)
        require(np.array_equal(original[ys[:,None],xs],decoded[t*4:b*4,l*4:r*4]),"BC3 mismatch")
    output=Path(dest)
    require(output.resolve()!=Path(ref).resolve(),"Keep original BVG1")
    output.parent.mkdir(exist_ok=True,parents=True)
    with output.open("wb") as file:
        file.write(HEADER.pack(b'BVG2',nv+len(extra),ni,nf,2048,2048,rw,height))
        file.write(morton(blocks))
        file.write(aux.tobytes())
        file.write(remapped.tobytes())
        file.write(attrs.tobytes())
        if extra:
            samples=np.frombuffer(data,'V12',nv*nf,end+nv*12).reshape(nf,nv)
            out=np.concatenate((samples,samples[:,extra]),axis=1)
            file.write(out.tobytes())
        else:
            file.write(data[end+nv*12:])
    print(f"{output.name} {nv+len(extra)} verts, padding {pad}, linear {rw}x{height}, {output.stat().st_size} bytes")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("actor",help="PAL actor folder code, for example BCGOK")
    cli.add_argument("blm",type=Path)
    cli.add_argument("reference",type=Path)
    cli.add_argument("output",type=Path)
    a=cli.parse_args()
    actor=a.actor.upper()
    nux=Cpk(a.archive).read(f"PAC/CMN/CH/{actor}/{actor}000.NUX")
    convert(nux,a.blm,a.reference,a.output)
