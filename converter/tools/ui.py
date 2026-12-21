"""Decode the PAL #AMA 0x30 interface, in its original 1280x720 coordinate space."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import struct

if __package__:
    from .cpk import Cpk
    from .ntxr import surfaces
else:
    from cpk import Cpk
    from ntxr import surfaces


CANVAS = (1280, 720)
LANGUAGES = ("SP", "UK", "FR", "IT", "DU")


def _read(data, addr, fmt):
    if addr < 0 or addr + struct.calcsize(">" + fmt) > len(data):
        raise ValueError(f"Truncated interface record at {addr:#x}")
    return struct.unpack_from(">" + fmt, data, addr)


def _offsets(data, addr, count):
    if count > len(data) // 4:
        raise ValueError("Invalid interface table length")
    return _read(data, addr, f"{count}I")


def read_texts(data: bytes) -> tuple[str, ...]:
    """LONG2_*.BIN uses byte offsets relative to the end of the offset table."""
    n, = _read(data, 0, "I")
    offsets = _offsets(data, 4, n)
    base = 4 + 4 * n
    out = []
    for off in offsets:
        if off & 1 or base + off + 2 > len(data):
            raise ValueError("Invalid text offset")
        start = end = base + off
        while end + 2 <= len(data) and data[end:end + 2] != b"\x00\x00":
            end += 2
        if end + 2 > len(data):
            raise ValueError("Missing UTF-16 terminator")
        out.append(data[start:end].decode("utf-16-be"))
    return tuple(out)


@dataclass(frozen=True)
class Glyph:
    gid: int
    uv: tuple
    bearing_x: float
    bearing_y: float
    advance: float


def read_glyphs(data: bytes) -> dict[str, Glyph]:
    """NFH glyph coordinates, including the GIDX of the original texture page.

    The 26.6 metrics agree with BurstLimitParseNfh in the PC project's
    src/burstlimit_cpk.cpp. In fixed cells bearing_x is the negative left edge
    and advance is the right edge. Tight boxes use a baseline and pen advance.
    """
    if data[:4] != b"NFH\x00":
        raise ValueError("Expected NFH")
    count, = _read(data, 8, "I")
    if not count or 0x450 + count * 32 > len(data):
        raise ValueError("Invalid NFH size")
    glyphs = {}
    for i in range(count):
        gid, x, y, bx, by, adv, w, h, char = _read(data, 0x450+32*i, "IHHhhh6xBBH")
        glyphs[chr(char)] = Glyph(gid, (x, y, x+w, y+h), bx/64, by/64, adv/64)
    return glyphs


def _ease(t, acceleration):
    # PAL keys use 0, 1, 2. Intermediates are approximated as a quadratic
    # with this initial slope, with exact endpoints in every case.
    return t * (acceleration + (1 - acceleration) * t)


def _rgba(packed):
    return tuple(((packed >> shift) & 255) / 255 for shift in (24, 16, 8, 0))


@dataclass(frozen=True)
class Track:
    kind: int
    frames: int
    loop: bool
    times: tuple
    modes: tuple
    values: tuple

    def sample(self, frame):
        if self.loop and self.frames:
            frame %= self.frames
        i = max(0, bisect_right(self.times, frame) - 1)
        a = self.values[i]
        if not self.modes[i] or i + 1 == len(self.times) or frame <= self.times[i]:
            return a
        b = self.values[i + 1]
        t = (frame - self.times[i]) / (self.times[i + 1] - self.times[i])
        out = list(a)
        if self.kind == 2:  # NUT slot, filter and wrap fields stay discrete.
            channels = range(4, 8)
            rate = _ease(t, a[2])
        else:
            channels = range(4 if self.kind == 3 else 3)
            rate = _ease(t, a[(3, 4, 2, 6)[self.kind]])
        for j in channels:
            if self.kind == 1 and self.modes[i] == 2:
                # Smooth translation keys. Endpoint tangents use clamped neighbours.
                p = self.values[max(0, i - 1)][j]
                q = self.values[min(len(self.times) - 1, i + 2)][j]
                x, y = a[j], b[j]
                out[j] = x + .5 * rate * (y - p + rate * (
                    2*p - 5*x + 4*y - q + rate * (3*(x-y) + q-p)))
            else:
                out[j] = a[j] + rate * (b[j] - a[j])
        if self.kind == 3:
            weight = _ease(t, a[7])
            tint = (round(255 * (x + (y - x) * weight))
                    for x, y in zip(_rgba(a[4]), _rgba(b[4])))
            out[4] = int.from_bytes(bytes(tint), "big")
        return tuple(out)


def _tracks(data, addr, kind):
    if not addr:
        return None, None
    fields = _read(data, addr, "I6H4I")
    result = []
    for index in (0, 1):
        count, duration = fields[1+2*index:3+2*index]
        if not count:
            result.append(None)
            continue
        when, values = fields[7+2*index:9+2*index]
        if not when or not values or when+4*count > len(data) or values+32*count > len(data):
            raise ValueError(f"Invalid track at {addr:#x}")
        dates = tuple(_read(data, when+4*i, "HH") for i in range(count))
        times, modes = zip(*dates)
        if any(b < a for a, b in zip(times, times[1:])):
            raise ValueError(f"Unordered track at {when:#x}")
        fmt = ("8f", "8f", "iIfI4f", "4fII2f")[kind+index]
        keys = tuple(_read(data, values+32*i, fmt) for i in range(count))
        result.append(Track(kind+index, duration, bool(fields[0] & (1 << index)),
                            times, modes, keys))
    return tuple(result)


@dataclass(frozen=True)
class Action:
    id: int
    flags: int
    frames: int
    next_id: int | None
    bounds: tuple
    inherit: int
    scale: Track | None
    position: Track | None
    texture: Track | None
    color: Track | None


@dataclass(frozen=True)
class Node:
    id: int
    flags: int
    action: int | None
    parent: int | None


@dataclass(frozen=True)
class Quad:
    """Corner order TL, TR, BR, BL before rotation and axis flips. UVs are pixels.

    slot=None is untextured, -1 needs the game's dynamic binding. Apply rgba
    as a multiplier, then tint.rgb by tint.a. Keep blend 1/2/3 distinct.
    """
    node: int
    action: int
    slot: int | None
    xy: tuple
    uv: tuple | None
    rgba: tuple
    tint: tuple
    blend: int
    z: float

    def scaled(self, width=960, height=544):
        """Return XY positions for a full-screen viewport."""
        return tuple((x * width / CANVAS[0], y * height / CANVAS[1]) for x, y in self.xy)


class OutlinedFont:
    """Original RPRO fixed-cell pages. Dynamic text alignment is approximate."""
    def __init__(self, cpk, size=64):
        self.size = size
        self.glyphs = {}
        self.bank = []
        for page in ("ALPHA", "TOKU"):
            stem = f"PAC/CMN/CMN/RPRO_EB_FUCHI{size}_{page}"
            self.glyphs.update(read_glyphs(cpk.read(stem + ".NFH")))
            self.bank.extend(surfaces(cpk.read(stem + ".NUT")))
        self.slots = {s.gid: i for i, s in enumerate(self.bank)}

    def line(self, text: str, target: Quad) -> tuple[Quad, ...]:
        """Fit one centered line to an axis-aligned external AMA placeholder."""
        (left, top), _, (right, bottom), _ = target.xy
        if target.slot != -1 or left >= right or top >= bottom:
            raise ValueError("Expected a text binding rectangle")
        # Use the PC menu art's 40px spacing proportions for the missing space.
        overlap, space = self.size / 20, self.size / 4
        cells, pen = [], 0
        for c in text:
            if c == " ":
                pen += space
                continue
            glyph = self.glyphs[c]
            cells.append((glyph, pen + glyph.bearing_x))
            pen += glyph.advance + glyph.bearing_x - overlap
        if not cells:
            return ()
        scale = min((right-left) / (pen+overlap), (bottom-top) / self.size)
        x0 = (left + right - (pen+overlap)*scale) / 2
        y = (top + bottom - self.size*scale) / 2
        quads = []
        for glyph, offset in cells:
            x = x0 + offset*scale
            w, h = (glyph.uv[2]-glyph.uv[0])*scale, (glyph.uv[3]-glyph.uv[1])*scale
            corners = ((x, y), (x+w, y), (x+w, y+h), (x, y+h))
            quads.append(Quad(target.node, target.action, self.slots[glyph.gid], corners,
                              glyph.uv, target.rgba, target.tint, target.blend, target.z))
        return tuple(quads)


@dataclass(frozen=True)
class _Pose:
    x: float = 0
    y: float = 0
    z: float = 0
    sx: float = 1
    sy: float = 1
    angle: float = 0
    rgba: tuple = (1, 1, 1, 1)

    def point(self, x, y):
        c, s = math.cos(self.angle), math.sin(self.angle)
        return (self.x + x*self.sx*c - y*self.sy*s, self.y + x*self.sx*s + y*self.sy*c)


class Ama:
    def __init__(self, data: bytes):
        if data[:8] != b"#AMA\x00\x00\x00\x30":
            raise ValueError("Expected PAL #AMA 0x30")
        nr, rt, na, at = _read(data, 16, "4I")
        offsets = _offsets(data, at, na)
        ids = {addr: i for i, addr in enumerate(offsets)}
        if 0 in ids or len(ids) != na:
            raise ValueError("Invalid action index")
        actions = []
        for i, addr in enumerate(offsets):
            row = _read(data, addr, "8I4f")
            flags, transform, material, extra, _, index, nxt, frames = row[:8]
            if i != index or (nxt and nxt not in ids):
                raise ValueError(f"Invalid action reference at {addr:#x}")
            inherit = _read(data, extra, "I")[0] if extra else 0
            actions.append(Action(i, flags, frames, ids.get(nxt), row[8:], inherit,
                                  *_tracks(data, transform, 0), *_tracks(data, material, 2)))
        self.actions = tuple(actions)
        self.roots = tuple(self._nodes(data, root, ids) for root in _offsets(data, rt, nr))

    @staticmethod
    def _nodes(data, root, ids):
        stack, result, visited = [(root, None)], [], set()
        while stack:
            addr, parent = stack.pop()
            if not addr:
                continue
            if addr in visited:
                raise ValueError("Cycle in AMA node links")
            visited.add(addr)
            flags, child, sibling, _, act, ident = _read(data, addr, "6I")
            if act and act not in ids:
                raise ValueError(f"Invalid node action at {addr:#x}")
            result.append(Node(ident, flags, ids.get(act), parent))
            stack.extend(((sibling, parent), (child, ident)))
        return tuple(result)

    def _resolve(self, ident, frame):
        elapsed, seen = 0, {}
        a = self.actions[ident]
        while a.next_id is not None and frame >= a.frames:
            if a.id in seen:
                # Status indicators and counters use rings of short actions.
                period = elapsed - seen[a.id]
                if period <= 0:
                    raise ValueError("Zero-duration AMA action loop")
                frame %= period
                if frame < a.frames:
                    break
                seen.clear()
            seen[a.id] = elapsed
            elapsed += a.frames
            frame -= a.frames
            a = self.actions[a.next_id]
        return a, frame

    def sample(self, root=0, frame=0.0) -> tuple[Quad, ...]:
        """Sample one root in painter order. Keep zero alpha and external slots."""
        if not (0 <= root < len(self.roots) and math.isfinite(frame) and frame >= 0):
            raise ValueError("Invalid root or frame")
        poses, quads = {None: _Pose()}, []
        for node in self.roots[root]:
            parent = poses[node.parent]
            if node.action is None:
                poses[node.id] = parent
                continue
            action, time = self._resolve(node.action, frame)
            x, y, z = action.position.sample(time)[:3] if action.position else (0, 0, 0)
            sx, sy, angle = action.scale.sample(time)[:3] if action.scale else (1, 1, 0)
            tex = action.texture.sample(time) if action.texture else None
            col = action.color.sample(time) if action.color else (1, 1, 1, 1, 0, 1)
            rgba = tuple(p*c for p, c in zip(parent.rgba, col[:4]))
            pose = _Pose(*parent.point(x, y), z+parent.z, sx*parent.sx, sy*parent.sy,
                         parent.angle + math.radians(angle), rgba)
            # Child inheritance is opt-in. E.g. LOGO's child is an absolute
            # white rectangle, whereas TOP's background follows its border.
            inherit = action.inherit
            pos = pose if inherit & 0x10 else parent
            size = pose if inherit & 0x08 else parent
            color = pose if inherit & 0x20 else parent
            poses[node.id] = _Pose(pos.x, pos.y, pos.z, size.sx, size.sy, size.angle, color.rgba)
            l, t, r, b = action.bounds
            if l == r or t == b:
                continue
            corners = tuple(pose.point(u, v) for u, v in ((l, t), (r, t), (r, b), (l, b)))
            quads.append(Quad(node.id, action.id, tex[0] if tex else None, corners,
                              tex[4:] if tex else None, rgba, _rgba(col[4]), col[5], pose.z))
        return tuple(sorted(quads, key=lambda quad: -quad.z))


def load_ui(cpk, name, language="SP"):
    """Find a FIX animation with the same-language texture bank, falling back to CMN."""
    for lang in (language.upper(), "CMN"):
        stem = f"PAC/{lang}/FIX/"
        anim, nut = stem + "_" + name.upper() + ".AMA", stem + name.upper() + ".NUT"
        if anim in cpk.entries:
            return Ama(cpk.read(anim)), tuple(surfaces(cpk.read(nut))) if nut in cpk.entries else ()
    raise KeyError(f"No {language}/CMN layout for {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("name", help="e.g. UICMN_LOGO, UICMN_TTEBK, UICMN_TTELG, UIMIN_TOP")
    parser.add_argument("--language", choices=LANGUAGES, default="SP")
    parser.add_argument("--root", type=int, default=0)
    parser.add_argument("--frame", type=float, default=0.0)
    parser.add_argument("--tracks", action="store_true", help="Include the raw keyframes for every action")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    cpk = Cpk(args.archive)
    ama, bank = load_ui(cpk, args.name, args.language)
    report = dict(canvas=CANVAS, root_count=len(ama.roots), action_count=len(ama.actions),
                  root=args.root, frame=args.frame,
                  atlas=[dict(slot=i, gid=hex(s.gid), size=[s.width, s.height], fmt=s.fmt)
                         for i, s in enumerate(bank)],
                  quads=[asdict(q) for q in ama.sample(args.root, args.frame)])
    if args.name.upper() == "UIMIN_TOP":
        report["text"] = read_texts(cpk.read(f"PAC/{args.language}/FIX/LONG2_MAINMENU.BIN"))
    if args.tracks:
        report["actions"] = [asdict(a) for a in ama.actions]
        report["roots"] = [[asdict(n) for n in nodes] for nodes in ama.roots]
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
