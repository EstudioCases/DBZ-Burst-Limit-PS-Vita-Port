"""Pack one BLM1 actor into a single draw for each BVA1-compatible pose."""
import argparse
from itertools import permutations
from pathlib import Path
import struct
from tempfile import NamedTemporaryFile

import numpy as np
if __package__:
    from .bake import GROUP, TEX, parse, pose_frames, require
else:
    from bake import GROUP, TEX, parse, pose_frames, require

HEADER = struct.Struct("<4s7I")


def textures(raw):
    result = {}
    at = 0
    while at < len(raw):
        gid, w, h = TEX.unpack_from(raw, at)
        at += TEX.size
        result[gid] = np.frombuffer(raw, np.uint8, w*h*4, at).reshape(h, w, 4)
        at += w*h*4
    return result


def pack_rects(sizes):
    """Consider compact skyline packings without rotating or scaling pixels."""
    ids = sorted(sizes, key=lambda gid: -sizes[gid][1])
    widths = {0}
    for w, h in sizes.values():
        require(0 < w <= 4096 and 0 < h <= 4096, "Albedo region too large")
        widths |= {v+w for v in widths if v+w <= 4096}
    widths = sorted({(x+7) & ~7 for x in widths if x >= max(w for w,h in sizes.values())})
    best = None
    orders = permutations(ids) if len(ids) <= 6 else [ids, sorted(ids,key=lambda x:-sizes[x][0])]
    for order in orders:
        for aw in widths:
            used = []
            for key in order:
                w,h = sizes[key]
                pos = [(max((b for l,t,r,b in used if l<x+w and r>x), default=0),x)
                       for x in [0]+[r for l,t,r,b in used] if x+w<=aw]
                if not pos:
                    break
                y,x = min(pos)
                if y+h > 4096:
                    break
                used.append((x,y,x+w,y+h))
            else:
                ah = max(b for l,t,r,b in used)
                score = (aw*ah, max(aw,ah), aw)
                if best is None or score < best[0]:
                    best = score, aw, ah, dict(zip(order, used))
    require(best is not None, "Actor does not fit a 4096x4096 atlas")
    return best[1:]


def atlas(raw, groups):
    source = textures(raw)
    bounds, records = {}, []
    # A black pair commutes with the subtractive ramp shader when a surface
    # originally had no ramp. Retain the full RGBA of each sampled row.
    # GOK022 has both 512x64 and 256x256 ramps. Keep both central
    # rows and extend a short ramp with its last texel for CLAMP.
    rw=max([256]+[source[g][0].shape[0] for h,_,_ in groups
                 for _,_,_,g,n in [GROUP.unpack(h)] if n==2])
    black = np.zeros((2,rw,4), np.uint8)
    black[:,:,3] = 255
    rows = [black]
    keys = {None:0}
    for header, skin, idx in groups:
        nv,ni,albedo,gradient,ntex = GROUP.unpack(header)
        h,w = source[albedo].shape[:2]
        # Keep the original half-float coordinates, including extrapolation.
        # Clamping the vertices would change interpolation over a triangle.
        uv = skin["bind"][:,6:].astype("<f2").astype(np.float64) * (w,h)
        require(np.isfinite(uv).all(), "Invalid UV coordinates")
        lo,hi = uv.min(axis=0),uv.max(axis=0)
        if albedo in bounds:
            a,b = bounds[albedo]
            lo,hi = np.minimum(lo,a), np.maximum(hi,b)
        bounds[albedo] = lo,hi
        key = gradient if ntex==2 else None
        if key not in keys:
            t = source[key]
            require(t.shape in ((256,256,4),(64,512,4)), "Unknown PAL gradient")
            keys[key] = len(rows)
            mid=len(t)//2
            rows.append(t[mid-1:mid+1,np.minimum(np.arange(rw),t.shape[1]-1)])
        records.append((albedo,uv,keys[key]))
    # All fragments are convex combinations of vertex coordinates. Reserve
    # both bilinear taps on each axis plus two texels of precision margin.
    origins,sizes = {},{}
    for gid,(a,b) in bounds.items():
        low = np.floor(a-.5).astype(np.int64)-2
        high = np.floor(b-.5).astype(np.int64)+4
        origins[gid] = low
        sizes[gid] = tuple(map(int,high-low))
    aw,ah,rects = pack_rects(sizes)
    sheet = np.zeros((ah,aw,4),np.uint8)
    for gid,(x,y,r,b) in rects.items():
        original = source[gid]
        h,w = original.shape[:2]
        u,v = origins[gid]
        xs = np.clip(np.arange(r-x)+u,0,w-1)
        ys = np.clip(np.arange(b-y)+v,0,h-1)
        sheet[y:b,x:r] = original[ys[:,None],xs]
    # Power-of-two height keeps the midpoint between each original pair
    # exactly representable even when the fragment coordinates are half.
    rh = 1 << (2*len(rows)-1).bit_length()
    ramp = np.zeros((rh,rw,4), np.uint8)
    ramp[:2*len(rows)] = np.concatenate(rows)
    attrs = []
    for gid,uv,row in records:
        x,y,r,b = rects[gid]
        st = (uv - origins[gid] + (x,y)) / (aw,ah)
        attrs.append(np.column_stack((st,np.full(len(st),(2*row+1)/rh))))
    return sheet,ramp,np.concatenate(attrs).astype("<f4")


def batch(src, dest):
    src,dest = Path(src),Path(dest)
    require(src.resolve() != dest.resolve(), "Use a separate destination")
    raw,maps,groups,poses,_ = parse(memoryview(src.read_bytes()))
    nf = len(poses)
    nv = sum(len(s) for _,s,_ in groups)
    ni = sum(len(i) for _,_,i in groups)
    require(0<nv<=65535 and 0<ni<=524288 and ni%3==0, "Invalid merged draw")
    with np.errstate(over="raise",invalid="raise"):
        sheet,ramp,attrs = atlas(raw,groups)
    ah,aw = sheet.shape[:2]
    rh,rw = ramp.shape[:2]
    total = HEADER.size+sheet.nbytes+ramp.nbytes+ni*2+nv*12*(nf+1)
    require(total<2**32,"BVG1 exceeds a 32-bit file")
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(dir=dest.parent,delete=False) as out, np.errstate(over="raise",invalid="raise"):
            tmp = Path(out.name)
            out.write(HEADER.pack(b"BVG1",nv,ni,nf,aw,ah,rw,rh))
            out.write(sheet.tobytes())
            out.write(ramp.tobytes())
            base = 0
            for _,skin,idx in groups:
                out.write((idx.astype("<u4")+base).astype("<u2").tobytes())
                base += len(skin)
            out.write(attrs.tobytes())
            skin = np.concatenate([s for _,s,_ in groups])
            chunk = max(1,min(32,131072//nv))
            for start in range(0,nf,chunk):
                verts = pose_frames(skin,poses[start:start+chunk])[...,:6].astype("<f2")
                require(np.isfinite(verts).all(),"FP16 overflow")
                out.write(verts.tobytes())
            require(out.tell()==total,"Invalid packed length")
        tmp.replace(dest)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    print(f"{dest} parts={len(groups)} -> 1 vertices={nv} indices={ni} frames={nf} "
          f"atlas={aw}x{ah} ramp={rw}x{rh} bytes={total}")


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("src",type=Path)
    cli.add_argument("dest",type=Path)
    a = cli.parse_args()
    batch(a.src,a.dest)
