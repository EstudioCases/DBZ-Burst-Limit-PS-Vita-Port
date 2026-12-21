"""Bake BLM1 poses for native Vita rendering. BVA1 is packed little endian."""
import argparse
from pathlib import Path
import struct
from tempfile import NamedTemporaryFile

import numpy as np


HEADER = struct.Struct("<4sIIII")
TEX = struct.Struct("<3I")
GROUP = struct.Struct("<5I")
SKIN = np.dtype([("bind", "<f4", 8), ("weights", "<f4", 4), ("joints", "<u2", 4)])


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse(data):
    magic, nt, ng, nf, nj = HEADER.unpack_from(data)
    require(magic == b"BLM1" and 0 < nt <= 64 and 0 < ng <= 128 and
            0 < nf <= 2000 and 0 < nj <= 512, "Invalid BLM1 header")
    at = HEADER.size
    maps = {}
    for i in range(nt):
        gid, w, h = TEX.unpack_from(data, at)
        require(gid not in maps and 0 < w <= 2048 and w % 8 == 0 and
                0 < h <= 2048, f"Invalid texture {i}")
        maps[gid] = (w, h)
        at += TEX.size + 4*w*h
        require(at <= len(data), f"Truncated texture {i}")
    textures = data[HEADER.size:at]
    groups = []
    total = at
    for i in range(ng):
        header = data[at:at+GROUP.size]
        nv, ni, albedo, ramp, count = GROUP.unpack(header)
        at += GROUP.size
        require(0 < nv <= 65535 and 0 < ni <= 524288 and ni % 3 == 0,
                f"Invalid group {i}")
        require(count in (1, 2) and albedo in maps and (count == 1 or ramp in maps),
                f"Invalid albedo or gradient in group {i}")
        skin = np.frombuffer(data, SKIN, nv, at)
        at += nv*SKIN.itemsize
        idx = np.frombuffer(data, "<u2", ni, at)
        at += ni*2
        require(idx.max() < nv and skin["joints"].max() < nj, f"Invalid index in group {i}")
        weights = skin["weights"]
        require(np.isfinite(skin["bind"]).all() and np.isfinite(weights).all() and
                np.allclose(weights.sum(axis=1), 1, atol=.002), f"Invalid vertex in group {i}")
        total += GROUP.size + 2*ni + 16*nv*nf
        groups.append((header, skin, idx))
    require(total < 2**32, "BVA1 exceeds 32-bit file range")
    require(at + nf*nj*48 == len(data), "BLM1 pose table has wrong size")
    poses = np.frombuffer(data, "<f4", offset=at).reshape(nf, nj, 3, 4)
    require(np.isfinite(poses).all(), "Nonfinite pose")
    return textures, maps, groups, poses, total


def pose_frames(skin, poses):
    """Match vita/model.c, using the original FP32 accumulation order."""
    out = np.zeros((len(poses), len(skin), 8), np.float32)
    out[:, :, 6:] = skin["bind"][:, 6:]
    for k in range(4):
        active = np.flatnonzero(skin["weights"][:, k])
        if not len(active):
            continue
        w = skin["weights"][active, k, None]
        mat = poses[:, skin["joints"][active, k]]
        for base in (0, 3):
            v = skin["bind"][active, base:base+3]
            term = mat[..., 0]*v[:, 0:1]
            term += mat[..., 1]*v[:, 1:2]
            term += mat[..., 2]*v[:, 2:3]
            if base == 0:
                term += mat[..., 3]
            out[:, active, base:base+3] += term*w
    return out


def bake(src, dest):
    src, dest = Path(src), Path(dest)
    require(src.resolve() != dest.resolve(), "Use a separate destination")
    textures, maps, groups, poses, total = parse(memoryview(src.read_bytes()))
    nf, nj = poses.shape[:2]
    dest.parent.mkdir(parents=True, exist_ok=True)
    lo, hi = np.full(8, np.inf), np.full(8, -np.inf)
    tmp = None
    try:
        with NamedTemporaryFile(dir=dest.parent, delete=False) as out, np.errstate(over="raise", invalid="raise"):
            tmp = Path(out.name)
            out.write(HEADER.pack(b"BVA1", len(maps), len(groups), nf, 0))
            out.write(textures)
            for header, skin, idx in groups:
                out.write(header)
                out.write(idx.tobytes())
                chunk = max(1, min(32, 131072 // len(skin)))
                for start in range(0, nf, chunk):
                    verts = pose_frames(skin, poses[start:start+chunk]).astype("<f2")
                    require(np.isfinite(verts).all(), "FP16 overflow")
                    f = verts.reshape(-1, 8).astype(np.float32)
                    lo = np.minimum(lo, f.min(axis=0))
                    hi = np.maximum(hi, f.max(axis=0))
                    out.write(verts.tobytes())
            require(out.tell() == total, "Unexpected BVA1 length")
        tmp.replace(dest)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    print(f"{dest} bytes={total} textures={len(maps)} groups={len(groups)} frames={nf} joints={nj} "
          f"vertices={sum(len(s) for _,s,_ in groups)} indices={sum(len(i) for _,_,i in groups)}")
    print("xyz normal uv", lo, hi)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("src", type=Path)
    cli.add_argument("dest", type=Path)
    args = cli.parse_args()
    bake(args.src, args.dest)
