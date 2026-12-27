"""BSK +0x20, the supplementary AMM layer for the aerial pose.

821A14B4 saves the secondary key in +794. 821A9DD4..9E5C
dispatches that key in the next AMM bank after the base clip.
Offline operation only. Preserve the underlying clock and hand tracks.
"""
from dataclasses import replace
from functools import lru_cache
import struct
import numpy as np
from combo_motion import MotionBank, BODY_RECORD


def secondary(action):
    if action is None:
        return -1
    return struct.unpack_from('>i', action.header, 32)[0]


def layers(raw, actor, *, contact_turns=False):
    second = MotionBank(raw, BODY_RECORD.get(actor, 12) + 1)

    @lru_cache(maxsize=256)
    def get(key):
        if key < 0 or key not in second.entries:
            return None
        clip = second.clip(key, contact_turns=contact_turns)
        # Shared air layers use GOK_ names even in a local AMM.
        # The rig remapper keys the suffix just like the shared bank.
        code = actor[2:]
        def rename(names):
            return [n.replace('GOK_', code + '_', 1) for n in names]
        return replace(clip, rotation_bones=rename(clip.rotation_bones),
                       translation_bones=rename(clip.translation_bones))
    return get


def overlay(base, addition):
    if addition is None:
        return base

    def apply(names, data, extra_names, extra_data):
        columns = list(names)
        targets = {b: i for i, b in enumerate(names)}
        # Some body-motion families keep another actor's prefix.
        suffixes = {b.split('_', 1)[-1]: b for b in names}
        extra_names = [suffixes.get(b.split('_', 1)[-1], b) for b in extra_names]
        for b in extra_names:
            if b not in targets:
                targets[b] = len(columns)
                columns.append(b)
        full = np.empty((base.frames, len(columns), 3), data.dtype)
        full[:, :len(names)] = data
        ix = np.minimum(np.arange(base.frames), addition.frames - 1)
        for i, b in enumerate(extra_names):
            full[:, targets[b]] = extra_data[ix, i]
        return columns, full

    rot, angles = apply(base.rotation_bones, base.angles,
                        addition.rotation_bones, addition.angles)
    tr, pos = apply(base.translation_bones, base.positions,
                    addition.translation_bones, addition.positions)
    return replace(base, rotation_bones=rot, angles=angles,
                   translation_bones=tr, positions=pos)
