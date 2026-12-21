"""Build a PAL logo/title animation test for the native 960x544 scanout."""
from __future__ import annotations

import argparse
from pathlib import Path
import struct

if __package__:
    from .ui import Cpk, LANGUAGES, OutlinedFont, load_ui, read_texts
else:
    from ui import Cpk, LANGUAGES, OutlinedFont, load_ui, read_texts


WIDTH, HEIGHT = 960, 544


def _abgr(rgba):
    channels = bytes(min(255, max(0, round(c * 255))) for c in rgba)
    return int.from_bytes(channels, "little")


class Sequence:
    def __init__(self):
        self.regions = {}
        self.draws = {}
        self.frames = []
        self.indices = []
        self.ranges = {}

    def _command(self, name, bank, q):
        color, tint = _abgr(q.rgba), _abgr(q.tint)
        if not (color >> 24) or (q.blend in (2, 3) and tint == 0xff000000):
            return None
        tl, tr, br, bl = q.scaled()
        if tl[0] != bl[0] or tr[0] != br[0] or tl[1] != tr[1] or bl[1] != br[1]:
            raise ValueError(f"{name} action {q.action} needs a rotated quad")
        x, y = round(tl[0]), round(tl[1])
        w, h = round(br[0] - tl[0]), round(br[1] - tl[1])
        if w < 0:
            x, w = x+w, -w
        if h < 0:
            y, h = y+h, -h
        if not w or not h or x >= WIDTH or y >= HEIGHT or x+w <= 0 or y+h <= 0:
            return None
        index = 0  # A color rectangle, including the 1280x720 title flash.
        if q.slot == -1:
            if name != "UICMN_TTELG" or q.action != 2:
                raise ValueError(f"Unresolved external texture in {name} action {q.action}")
        elif q.slot is not None:
            tex = bank[q.slot]
            l, t, r, b = map(int, q.uv)
            if not (0 <= l < r <= tex.width and 0 <= t < b <= tex.height):
                raise ValueError(f"Bad atlas coordinates in {name} action {q.action}")
            if tr[0] < tl[0] or bl[1] < tl[1] or (l, t, r, b) != q.uv:
                raise ValueError(f"Unsupported atlas transform in {name} action {q.action}")
            key = tex.gid, l, t, r, b
            if key not in self.regions:
                self.regions[key] = (len(self.regions) + 1, tex)
            index = self.regions[key][0]
        command = (index, x, y, w, h, color, tint, q.blend)
        return self.draws.setdefault(command, len(self.draws))

    def add(self, layers):
        refs = []
        for name, bank, quads in layers:
            for quad in quads:
                ref = self._command(name, bank, quad)
                if ref is not None:
                    refs.append(ref)
        key = tuple(refs)
        if key not in self.ranges:
            self.ranges[key] = len(self.indices), len(key)
            self.indices.extend(key)
        self.frames.append(self.ranges[key])

    def write(self, out):
        from PIL import Image
        out.parent.mkdir(exist_ok=True, parents=True)
        with out.open("wb") as stream:
            stream.write(struct.pack("<4s6I", b"BLU1", WIDTH, HEIGHT, len(self.regions),
                                     len(self.draws), len(self.frames), len(self.indices)))
            for (gid, l, t, r, b), (_, tex) in self.regions.items():
                # Filter the atlas region once for Vita. Keep the AMA UVs for audit.
                w = max(1, round((r-l) * WIDTH / 1280))
                h = max(1, round((b-t) * HEIGHT / 720))
                stream.write(struct.pack("<7I", gid, l, t, r, b, w, h))
                region = tex.pixels().crop((l, t, r, b))
                stream.write(region.resize((w, h), Image.Resampling.BILINEAR).tobytes())
            for draw in self.draws:
                stream.write(struct.pack("<I4i3I", *draw))
            for start, count in self.frames:
                stream.write(struct.pack("<2I", start, count))
            stream.write(struct.pack(f"<{len(self.indices)}I", *self.indices))


def pack(cpk, out, language="SP", scene="all", prompt=False):
    seq = Sequence()
    if scene in ("all", "logos"):
        logo, bank = load_ui(cpk, "UICMN_LOGO", language)
        frames = sum(a.frames for a in logo.actions if a.texture)
        for frame in range(frames):
            seq.add([("UICMN_LOGO", bank, logo.sample(0, frame))])
    if scene in ("all", "title"):
        bg, bg_bank = load_ui(cpk, "UICMN_TTEBK", language)
        fg, fg_bank = load_ui(cpk, "UICMN_TTELG", language)
        frames = max(fg.actions[n.action].frames for n in fg.roots[0] if n.action is not None)
        extra = 0
        if prompt:
            font = OutlinedFont(cpk)
            text = read_texts(cpk.read(f"PAC/{language}/FIX/LONG2_MENUCOMMON.BIN"))[10]
            extra = fg.actions[4].frames
        for frame in range(frames + extra):
            layers = [("UICMN_TTEBK", bg_bank, bg.sample(0, frame)),
                      ("UICMN_TTELG", fg_bank, fg.sample(0, frame))]
            if frame >= frames:
                anchor, = fg.sample(1, frame)
                layers.append(("RPRO", font.bank, font.line(text, anchor)))
            seq.add(layers)
    if not seq.frames:
        raise ValueError("No AMA frames")
    seq.write(Path(out))
    return seq


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--language", choices=LANGUAGES, default="SP")
    parser.add_argument("--scene", choices=("all", "logos", "title"), default="all")
    parser.add_argument("--prompt", action="store_true",
                        help="Preview one additional period of the dynamic START prompt (estimated font)")
    args = parser.parse_args()
    result = pack(Cpk(args.archive), args.out, args.language, args.scene, args.prompt)
    print(f"{len(result.frames)} frames, {len(result.ranges)} distinct lists, "
          f"{len(result.draws)} commands, {len(result.regions)} texture regions, "
          f"{args.out.stat().st_size} bytes")
