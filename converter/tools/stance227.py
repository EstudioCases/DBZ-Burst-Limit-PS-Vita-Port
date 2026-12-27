"""Alternate PAL stances whose transformation does not change the mesh.

The legacy BL216 banks have one set per physical model. Only differing slots
are appended to an actor's B27P page so switching states uses no file I/O.
Profile numbers above 57 exist only in the generated metadata.
"""
import struct
from pathlib import Path
import numpy as np
from pack_basic import source, skeleton, packet, JOINTS
from compact_basic import compress

ROOT = Path(__file__).resolve().parents[1]
# mesh -> logical transformation and overridden ground BSKs
EXTRA = {2: (1, (0,)), 5: (1, (0,)), 39: (1, (0,)),
         41: (3, (0, 1, 8, 9, 10)), 13: (1, (0, 1)),
         56: (1, (0, 1)), 57: (1, (0, 1))}
PROFILE = {m: 58+i for i, m in enumerate(EXTRA)}


def extend(pack, models, rows):
    output = list(models)
    actions = list(rows)
    assert len(models) == 58
    by_id = {int(m['model']): m for m in models}
    for model, (state, slots) in EXTRA.items():
        item = by_id[model]
        logical = str(PROFILE[model])
        output.append(dict(item, model=logical))
        profiles, _, _ = source(pack, item['name'])
        count = 0
        for row in rows:
            if int(row['model']) != model:
                continue
            r = dict(row, model=logical)
            slot = int(r['bsk'])
            if slot in slots:
                act = profiles[4+state][slot]
                assert act.bank in (0, 2)
                r.update(profile=str(4+state), bank=str(act.bank), amm=str(act.motion))
                count += 1
            actions.append(r)
        assert count == len(slots)
    return output, actions


def encode(pack, item, common):
    model = int(item['model'])
    actor = item['name']
    state, slots = EXTRA[model]
    stem = f"PAC/CMN/CH/{actor}/{actor}{int(item['code']):03}"
    with (ROOT/'build/data/combos.amv').open('rb') as amv:
        tag, n, *offsets = struct.unpack('<4s59I', amv.read(240))
        assert tag == b'AMV1' and n == 58
        rig, used, bind = skeleton(pack, stem, model, amv, offsets)
        amv.seek(offsets[model])
        mod, nv, nj = struct.unpack('<3I', amv.read(12))
        assert (mod, nj) == (model, len(used))
        amv.read(12)
        vertices = np.frombuffer(amv.read(nv*48), '<f4').reshape(-1, 12)
        limit = float(np.abs(vertices[:, :3]).sum(axis=1).max())
    contacts = np.asarray([rig.names.index(actor[2:]+'_'+s) for s in JOINTS])
    profiles, body, hands = source(pack, actor)
    frames = 0
    cues, poses, centers, depths, deltas = [], [], [], [], []
    for slot in slots:
        act = profiles[4+state][slot]
        bank = body if act.bank == 2 else common
        clip = bank.clip(act.motion)
        h, q, xz = packet(rig, used, bind, act, clip, hands, bank is common, contacts)
        assert q.nbytes == xz.nbytes == len(h)*120
        delta = np.zeros((len(h), 2), '<f4')
        delta[1:] = np.diff(h['root'], axis=0)[:, (0, 2)]
        cues.append(struct.pack('<4I', slot, act.motion, frames, len(h)))
        poses.append(h)
        centers.append(q.tobytes())
        depths.append(xz.tobytes())
        deltas.append(delta.tobytes())
        frames += len(h)
    palette = np.concatenate(poses)
    palette.dtype.names = ('root', 'face', 'mat')
    packed, _ = compress(palette, nj, model, 'stance', limit)
    data = b''.join(cues+centers+depths+deltas+[packed])
    assert len(data) == 16*len(slots) + frames*(264 + 24*nj)
    assert len(slots) <= 5 and frames <= 1024
    return data, (state, PROFILE[model], nj, frames, len(slots))
