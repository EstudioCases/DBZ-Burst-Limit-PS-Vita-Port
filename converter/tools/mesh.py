"""Read Xbox 360 Burst Limit #NUX models into NumPy arrays for conversion."""
from __future__ import annotations

from dataclasses import dataclass
import struct

import numpy as np


@dataclass(frozen=True)
class Texture:
    id: int
    wrap_s: int
    wrap_t: int
    min_filter: int
    mag_filter: int
    mip_mode: int
    mip_flags: int
    raw: bytes


@dataclass(frozen=True)
class Material:
    offset: int
    flags: int
    src_blend: int
    dst_blend: int
    alpha_test: int
    alpha_func: int
    alpha_ref: int
    cull: int
    textures: tuple[Texture, ...]
    raw: bytes


@dataclass
class Group:
    name: str
    object_index: int
    group_index: int
    parent_bone: int
    materials: tuple[Material, ...]
    positions: np.ndarray
    normals: np.ndarray
    uvs: np.ndarray
    colors: np.ndarray
    triangles: np.ndarray
    bones: np.ndarray | None
    weights: np.ndarray | None

    @property
    def uv(self):
        return self.uvs[:, 0, :]

    @property
    def texture_ids(self):
        return tuple(t.id for m in self.materials for t in m.textures)


@dataclass
class Model:
    id: int
    offset: int
    bone_count: int
    groups: list[Group]


def _strip(indices, vertex_count):
    """Expand strips with 0xffff restart, advancing parity on degenerate faces too."""
    starts = np.where(indices == 65535, np.arange(len(indices)) + 1, 0)
    if np.any((indices != 65535) & (indices >= vertex_count)):
        raise ValueError("Vertex index outside NDXR group")
    a, b, c = indices[:-2], indices[1:-1], indices[2:]
    valid = (a != b) & (a != c) & (b != c) & (a != 65535) & (b != 65535) & (c != 65535)
    offsets = np.nonzero(valid)[0]
    odd = ((offsets - np.maximum.accumulate(starts)[offsets]) & 1) != 0
    x, y = a[valid], b[valid]
    return np.column_stack((np.where(odd, y, x), np.where(odd, x, y), c[valid])).astype(np.uint16)


def _material(blob, at, limit):
    if at < 0x30 or at + 32 > limit:
        raise ValueError("NDXR material outside descriptor block")
    flags, src, count, dst, test, func, ref, cull = struct.unpack_from(">I4xHHHBBHH", blob, at)
    end = at + 32 + 24 * count
    if end > limit:
        raise ValueError("Invalid NDXR sampler count")
    textures = tuple(
        Texture(*struct.unpack_from(">I8x6B", blob, p), bytes(blob[p:p+24]))
        for p in range(at + 32, end, 24)
    )
    return Material(at, flags, src, dst, test, func, ref, cull, textures, bytes(blob[at:end]))


def _model(buf, offset, mid):
    if offset + 48 > len(buf) or buf[offset:offset+4] != b"NDXR":
        raise ValueError("Expected NDXR model")
    size, version, objects, _, bones, ds, il, vl, al = struct.unpack_from(">I4H4I", buf, offset + 4)
    if version != 0x200 or offset + size > len(buf) or ds < objects * 48:
        raise ValueError("Invalid NDXR header")
    data = buf[offset:offset+size]
    ib = 0x30 + ds
    vb = ib + il
    ab = vb + vl
    strings = ab + al
    if strings > size:
        raise ValueError("Truncated NDXR clumps")
    names = bytes(data[strings:])
    groups = []
    for i in range(objects):
        name_id, parent, count, start = struct.unpack_from(">I4xhHI", data, 0x30 + i * 0x30 + 32)
        name = names[name_id:].split(b"\0", 1)[0].decode("cp932")
        if start < 0x30 or start + count * 48 > ib:
            raise ValueError("NDXR group outside descriptor block")
        for j in range(count):
            at = start + j * 48
            xs, vs, es, nv, fmt, uvfmt = struct.unpack_from(">IIIHBB", data, at)
            mats = tuple(_material(data, off, ib) for off in struct.unpack_from(">4I", data, at+16) if off)
            ni, kind = struct.unpack_from(">HH", data, at+32)
            if (fmt, uvfmt, kind) not in ((6, 0x12, 0), (6, 0x22, 0), (0x11, 0x12, 4)):
                raise ValueError(f"Unknown NDXR vertex layout: {fmt:#x}/{uvfmt:#x}/{kind}")
            uv_count = uvfmt >> 4
            weighted = fmt == 0x11
            head = 0 if weighted else 20
            stride = head + 4 + 4 * uv_count
            if xs + ni*2 > il or vs + stride*nv > vl or (weighted and es + nv*64 > al):
                raise ValueError("Truncated NDXR group")
            tri = _strip(np.frombuffer(data, ">u2", ni, ib + xs), nv)
            v = np.ndarray((nv,), dtype=np.dtype([
                ("head", "V" + str(head)), ("abgr", "u1", (4,)), ("uv", ">f2", (uv_count, 2))
            ]), buffer=data, offset=vb + vs)
            # PAL 8in32 vertex fetch reads the low byte first, as in guest_draw.c.
            rgba = np.ascontiguousarray(v["abgr"][:, [3, 2, 1, 0]])
            uvs = v["uv"].astype(np.float32)
            if weighted:
                geom = np.frombuffer(data, dtype=np.dtype([
                    ("pos", ">f4", (4,)), ("norm", ">f4", (4,)),
                    ("joints", ">u4", (4,)), ("weights", ">f4", (4,))
                ]), count=nv, offset=ab + es)
                joints = geom["joints"].astype(np.uint32)
                weights = geom["weights"].astype(np.float32)
            else:
                geom = np.ndarray((nv,), dtype=np.dtype([
                    ("pos", ">f4", (3,)), ("norm", ">f2", (4,))
                ]), buffer=data, offset=vb + vs, strides=(stride,))
                joints = weights = None
            positions = geom["pos"][:, :3].astype(np.float32)
            normals = geom["norm"][:, :3].astype(np.float32)
            groups.append(Group(name, i, j, parent, mats, positions, normals, uvs,
                                rgba, tri, joints, weights))
    return Model(mid, offset, bones, groups)


def read_nux(data: bytes) -> list[Model]:
    """Decode all NDXR models, without applying skeletal transforms or merging face variants."""
    buf = memoryview(data)
    if buf[:4] == b"NDXR":
        return [_model(buf, 0, 0)]
    nub = struct.unpack_from(">I", buf, 8)[0] if buf[:4] == b"#NUX" and len(buf) >= 12 else 0
    if nub + 32 > len(buf) or buf[nub:nub+4] != b"#NUB":
        raise ValueError("Expected #NUB in model file")
    size, count, first = struct.unpack_from(">III", buf, nub + 4)
    if not (32 + 8 * count <= first <= size <= len(buf) - nub):
        raise ValueError("Invalid #NUB offsets")
    result = []
    for i in range(count):
        off, mid = struct.unpack_from(">II", buf, nub + 32 + 8 * i)
        result.append(_model(buf[:nub + size], nub + first + off, mid))
    return result


@dataclass
class Skeleton:
    names: list[str]
    parents: np.ndarray
    translations: np.ndarray
    rotations: np.ndarray
    scales: np.ndarray
    bind: np.ndarray
    inverse_bind: np.ndarray

    def matrices(self, translations=None, rotations=None, scales=None):
        """Column-vector world matrices from local TRS; rotations are xyzw quaternions."""
        return world_matrices(self.parents, self.translations if translations is None else translations,
                              self.rotations if rotations is None else rotations,
                              self.scales if scales is None else scales)

    def skin(self, group, world):
        """Evaluate skinned positions and unit normals using current world matrices."""
        if group.bones is None:
            if group.parent_bone < 0:
                return group.positions.copy(), group.normals.copy()
            transforms = world[group.parent_bone][None, :, :]
        else:
            matrices = (world @ self.inverse_bind)[group.bones]
            transforms = np.einsum("ni,nijk->njk", group.weights, matrices)
        basis = transforms[:, :3, :3]
        pos = np.einsum("nij,nj->ni", basis, group.positions) + transforms[:, :3, 3]
        normals = np.einsum("nij,nj->ni", basis, group.normals)
        normals /= np.maximum(1e-8, np.linalg.norm(normals, axis=1, keepdims=True))
        return pos, normals


def world_matrices(parents, translations, rotations, scales):
    q = np.asarray(rotations, dtype=np.float64)
    x, y, z, w = (q / np.maximum(1e-10, np.linalg.norm(q, axis=1, keepdims=True))).T
    local = np.zeros((len(q), 4, 4), dtype=np.float64)
    local[:, :3, :3] = np.stack((
        1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w),
        2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w),
        2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)
    ), axis=1).reshape((-1, 3, 3)) * np.asarray(scales)[:, None, :]
    local[:, :3, 3] = translations
    local[:, 3, 3] = 1
    for i, parent in enumerate(parents):
        if parent >= i or parent < -1:
            raise ValueError("Invalid AMO node hierarchy")
        if parent >= 0:
            local[i] = local[parent] @ local[i]
    return local.astype(np.float32)


def amb_records(data):
    """Yield (entry ID, type, memoryview) from the AMB records in disc order."""
    blob = memoryview(data)
    if blob[:4] != b"#AMB" or len(blob) < 32:
        raise ValueError("Expected #AMB")
    count, at = struct.unpack_from(">II", blob, 16)
    if at + count * 16 > len(blob):
        raise ValueError("Invalid AMB directory")
    for i in range(count):
        pos, size, kind, key = struct.unpack_from(">IIiH", blob, at + i * 16)
        if pos + size > len(blob):
            raise ValueError("Invalid AMB record")
        yield key, kind, blob[pos:pos+size]


def read_skeleton(amb_data: bytes) -> Skeleton:
    """Read the first #AMO from a character .AMB or a standalone #AMO."""
    if amb_data[:4] == b"#AMO":
        amo = memoryview(amb_data)
    else:
        amo = next((b for _, _, b in amb_records(amb_data) if b[:4] == b"#AMO"), None)
    if amo is None or len(amo) < 48:
        raise ValueError("No character #AMO")
    count, nodes, _, _, _, names_offset = struct.unpack_from(">6I", amo, 16)
    if not count or max(names_offset, nodes) + 32 * count > len(amo):
        raise ValueError("Invalid AMO table")
    names = []
    parents = np.empty(count, dtype=np.int32)
    trs = np.empty((count, 3, 4), dtype=np.float32)
    for i in range(count):
        at = nodes + 32 * i
        idx, prop, _, _, parent = struct.unpack_from(">5I", amo, at)
        if idx != i or (parent and (parent < nodes or (parent - nodes) % 32)):
            raise ValueError("Invalid AMO node reference")
        parents[i] = (parent - nodes) // 32 if parent else -1
        transform, = struct.unpack_from(">I", amo, prop+8)
        trs[i] = np.frombuffer(amo, ">f4", 12, transform).reshape(3, 4)
        p = names_offset + 32 * i
        names.append(bytes(amo[p:p+32]).split(b"\x00", 1)[0].decode("cp932"))
    translations = trs[:, 1, :3].copy()
    rotations = trs[:, 0, :].copy()
    scales = trs[:, 2, :3].copy()
    bind = world_matrices(parents, translations, rotations, scales)
    return Skeleton(names, parents, translations, rotations, scales, bind, np.linalg.inv(bind))


def bind_face(models, amb_data, expression=0) -> list[Group]:
    """Body plus one head-local expression moved into the body's bind pose.

    Pass bytes of the corresponding .AMB or a previously decoded Skeleton.
    Returned face vertices are attached rigidly to the head joint for skin().
    """
    from dataclasses import replace

    rig = amb_data if isinstance(amb_data, Skeleton) else read_skeleton(amb_data)
    head = next((i for i, name in enumerate(rig.names) if name.endswith("_HEAD")), None)
    face = next((m for m in models[1:] if m.id == expression), None)
    if head is None or face is None:
        raise ValueError("Missing head node or requested facial expression")
    transform = rig.bind[head]
    result = list(models[0].groups)
    for g in face.groups:
        joints = np.full((len(g.positions), 4), head, dtype=np.uint32)
        weights = np.zeros(joints.shape, dtype=np.float32)
        weights[:, 0] = 1
        result.append(replace(g, positions=g.positions @ transform[:3, :3].T + transform[:3, 3],
                              normals=g.normals @ transform[:3, :3].T, bones=joints, weights=weights))
    return result
