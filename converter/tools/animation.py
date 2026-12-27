"""Read Burst Limit AMM motions, with interpolation in local joint space."""
from __future__ import annotations

from dataclasses import dataclass
import struct

import numpy as np

if __package__:
    from .mesh import Skeleton, amb_records
else:
    from mesh import Skeleton, amb_records


def _xyz_to_quat(angles):
    """Extrinsic XYZ rotations, returned as xyzw quaternions."""
    x, y, z = (angles * 0.5).T
    sx, sy, sz = np.sin(x), np.sin(y), np.sin(z)
    cx, cy, cz = np.cos(x), np.cos(y), np.cos(z)
    return np.column_stack((
        sx*cy*cz - cx*sy*sz, cx*sy*cz + sx*cy*sz,
        cx*cy*sz - sx*sy*cz, cx*cy*cz + sx*sy*sz
    ))


@dataclass
class Clip:
    index: int
    frames: int
    flags: int
    rotation_bones: list[str]
    translation_bones: list[str]
    angles: np.ndarray
    positions: np.ndarray

    def local(self, rig: Skeleton, frame: float):
        """Return full (translation, rotation, scale) arrays, retaining unauthored bind joints."""
        frame = min(max(float(frame), 0.0), self.frames - 1)
        a = int(frame)
        b = min(a + 1, self.frames - 1)
        factor = frame - a
        names = {name: i for i, name in enumerate(rig.names)}
        translations, rotations = rig.translations.copy(), rig.rotations.copy()
        q = _xyz_to_quat((1 - factor) * self.angles[a] + factor * self.angles[b])
        tr = (1 - factor) * self.positions[a] + factor * self.positions[b]
        for j, name in enumerate(self.rotation_bones):
            if name in names:
                rotations[names[name]] = q[j]
        for j, name in enumerate(self.translation_bones):
            if name in names:
                translations[names[name]] += tr[j]
        return translations, rotations, rig.scales.copy()

    def sample(self, rig: Skeleton, frame: float):
        """Evaluate a fractional source frame and return joint world matrices."""
        return rig.matrices(*self.local(rig, frame))


class MotionBank:
    """The first #AMM record in a character's M0.AMB holds the fighter's motion set."""
    def __init__(self, data: bytes, record=None):
        if data[:4] == b"#AMM":
            self.buf = memoryview(data)
        else:
            self.buf = next((b for key, _, b in amb_records(data)
                             if b[:4] == b"#AMM" and (record is None or key == record)), None)
        if self.buf is None or len(self.buf) < 32:
            raise ValueError("No matching #AMM record")
        count, start, bones, names = struct.unpack_from(">4I", self.buf, 16)
        if start + count * 8 > len(self.buf) or names + bones * 32 > len(self.buf):
            raise ValueError("Truncated #AMM table")
        self.names = [bytes(self.buf[j:j+32]).split(b"\0", 1)[0].decode("cp932")
                      for j in range(names, names + 32 * bones, 32)]
        self.entries = {}
        for i in range(count):
            frames, flags, offset = struct.unpack_from(">HHI", self.buf, start + i * 8)
            if frames and offset:
                if offset + 8 * bones > len(self.buf):
                    raise ValueError("Truncated #AMM key table")
                self.entries[i] = (frames, flags, offset)

    def clip(self, index: int, *, contact_turns=False) -> Clip:
        frames, flags, start = self.entries[index]
        if frames * len(self.names) > 2_000_000:
            raise ValueError("Unreasonable AMM clip dimensions")
        names = [[], []]
        values = [[], []]
        timeline = np.arange(frames)
        for i, name in enumerate(self.names):
            channels, at = struct.unpack_from(">II", self.buf, start + i * 8)
            if at + channels * 16 > len(self.buf):
                raise ValueError("Invalid AMM channel pointer")
            for j in range(channels):
                kind, wide, count, fmt, times, data = struct.unpack_from(">4H2I", self.buf, at + j * 16)
                if kind not in (0, 1) or wide not in (0, 1) or fmt not in (0, 1) or count == 0:
                    raise ValueError(f"Unknown AMM channel {kind}/{wide}/{count}/{fmt}")
                keys = np.frombuffer(self.buf, ">u2" if wide else "u1", count, times)
                if keys[-1] >= frames or np.any(keys[1:] <= keys[:-1]):
                    raise ValueError(f"Invalid timestamps in clip {index}, bone {name}")
                curve = np.frombuffer(self.buf, ">f4" if kind else ">i2", count * 3, data).reshape(count, 3)
                # Angles are binary turns. Unwrap before interpolation through +pi / -pi.
                if kind == 0:
                    if contact_turns:
                        # The PAL pose builder reads *unsigned* turns. It
                        # converts to float radians, truncates back to a
                        # half angle for the quaternion trig table and only
                        # then interpolates between authored keys. Both
                        # float32 roundings matter on exact half turns.
                        angle = curve.view('>u2').astype(np.float32)
                        angle *= np.float32(np.pi / 32768.)
                        angle *= np.float32(32768. / np.pi)
                        curve = np.floor(angle * .5).astype(np.int32) * 2
                    curve = np.unwrap(curve * (np.pi / 32768), axis=0)
                values[kind].append(np.column_stack([np.interp(timeline, keys, c) for c in curve.T]))
                names[kind].append(name)
        arrays = [(np.stack(v, axis=1).astype(np.float32) if v else
                   np.empty((frames, 0, 3), dtype=np.float32)) for v in values]
        return Clip(index, frames, flags, *names, *arrays)


def read_clip(data: bytes, index=0, record=None) -> Clip:
    return MotionBank(data, record).clip(index)



@dataclass(frozen=True)
class Event:
    frame: int
    slot: int
    mode: int
    words: tuple[int, int, int, int]


@dataclass(frozen=True)
class Track:
    kind: int
    events: tuple[Event, ...]


@dataclass(frozen=True)
class Action:
    slot: int
    motion: int
    bank: int
    frame_limit: int
    extra_motions: tuple[int, int, int]
    tracks: tuple[Track, ...]
    header: bytes

    def events(self, kind: int):
        """Keys of one type in authored order. Repeated frames are intentional."""
        return (e for track in self.tracks if track.kind == kind for e in track.events)


def read_actions(data: bytes, record=None) -> dict[int, Action]:
    """Decode #BSK action headers and raw timeline keys, preserving sparse action IDs.

    Based on the on-disc fields and the track layout documented in the PC
    project's burstlimit_kicharge.cpp. Does not emulate the battle VM.
    """
    if data[:4] == b"#BSK":
        bsk = memoryview(data)
    else:
        bsk = next((b for key, _, b in amb_records(data)
                    if b[:4] == b"#BSK" and (record is None or key == record)), None)
    if bsk is None or len(bsk) < 32:
        raise ValueError("No matching #BSK record")
    count, start = struct.unpack_from(">II", bsk, 16)
    if start + 4 * count > len(bsk):
        raise ValueError("Truncated #BSK table")
    actions = {}
    for i in range(count):
        off, = struct.unpack_from(">I", bsk, start + i * 4)
        if not off:
            continue
        if off + 48 > len(bsk):
            raise ValueError(f"Truncated action {i}")
        motion, bank, cap = struct.unpack_from(">HHI", bsk, off)
        extras = struct.unpack_from(">3i", bsk, off + 24)
        num, table = struct.unpack_from(">II", bsk, off + 40)
        if table + 8 * num > len(bsk):
            raise ValueError(f"Truncated track directory in action {i}")
        tracks = []
        for j in range(num):
            kind, length, pos = struct.unpack_from(">HHI", bsk, table + 8 * j)
            if pos + length * 20 > len(bsk):
                raise ValueError(f"Truncated events in action {i}")
            events = tuple(Event(frame, slot, mode, (a, b, c, d))
                           for frame, slot, mode, a, b, c, d in
                           struct.iter_unpack(">HBB4I", bsk[pos:pos + length*20]))
            tracks.append(Track(kind, events))
        actions[i] = Action(i, motion, bank, cap, extras, tuple(tracks), bytes(bsk[off:off+48]))
    return actions



@dataclass
class ActionClip:
    """One local M0 action with its M1 hand poses. Frame is in authored pose units."""
    action: Action
    body: Clip
    overlays: dict[tuple[int, int], Clip]

    @property
    def frames(self):
        return min(self.body.frames, self.action.frame_limit or self.body.frames)

    def channels(self, frame):
        """Active type-6 channel values, including the expression in channel 2."""
        result = {}
        for e in self.action.events(6):
            if e.frame <= frame:
                result[e.words[0]] = (e.words[1], e.frame)
        return result

    def local(self, rig: Skeleton, frame: float):
        frame = min(max(float(frame), 0.0), self.frames - 1)
        tr, q, scale = self.body.local(rig, frame)
        names = {name: i for i, name in enumerate(rig.names)}
        for channel, (pose, since) in self.channels(frame).items():
            clip = self.overlays.get((channel, pose))
            if clip is None:
                continue
            overlay_tr, overlay_q, _ = clip.local(rig, frame - since)
            for name in clip.rotation_bones:
                if name in names:
                    q[names[name]] = overlay_q[names[name]]
            for name in clip.translation_bones:
                if name in names:
                    tr[names[name]] = overlay_tr[names[name]]
        return tr, q, scale

    def sample(self, rig: Skeleton, frame: float):
        return rig.matrices(*self.local(rig, frame))


def read_action(m0_data: bytes, m1_data: bytes, slot: int = 0) -> ActionClip:
    """Load a fighter-specific action. Shared motion banks need separate retargeting."""
    action = read_actions(m0_data)[slot]
    if action.bank != 2:
        raise ValueError(f"Action {slot} uses bank {action.bank}, not the fighter motion bank")
    body = read_clip(m0_data, action.motion)
    hands = [MotionBank(m1_data, i) for i in range(2)]
    overlays = {}
    for e in action.events(6):
        channel, pose = e.words[:2]
        if channel < 2 and pose in hands[channel].entries and (channel, pose) not in overlays:
            overlays[channel, pose] = hands[channel].clip(pose)
    return ActionClip(action, body, overlays)
