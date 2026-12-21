"""Build read-only PAL Ad Hoc menu overlays using the disc's own fonts and artwork."""
from __future__ import annotations

from pathlib import Path
import struct

import numpy as np
from PIL import Image, ImageFilter

if __package__:
    from .cpk import Cpk, crilayla
    from .ntxr import surfaces
    from .ui import read_glyphs
else:
    from cpk import Cpk, crilayla
    from ntxr import surfaces
    from ui import read_glyphs


# The Xbox artwork is split differently in the UK and continental editions.
# The two descriptions on UIMIN_TOP are in English in all five PAL locales.
LABELS = {
    "UK": ("AD HOC BATTLE", ("AD HOC",),
           ("CHALLENGE A NEARBY", "PLAYER VIA AD HOC."),
           ("FIGHT THE CPU OR", "A NEARBY FRIEND", "VIA AD HOC."),
           ("TAKE ON CHALLENGES", "AND BEAT YOUR", "PERSONAL BEST.")),
    "SP": ("BATALLA AD HOC", ("BATALLA", "AD HOC"),
           ("RETA A UN JUGADOR", "CERCANO EN AD HOC."),
           ("ENFRÉNTATE A LA CPU", "O A UN AMIGO CERCANO", "EN MODO AD HOC."),
           ("SUPERA LOS RETOS", "Y BATE TUS PROPIOS", "RÉCORDS.")),
    "DU": ("AD-HOC-KAMPF", ("AD HOC", "KAMPF"),
           ("FORDERE JEMANDEN", "IN DEINER NÄHE HERAUS."),
           ("KÄMPFE GEGEN DIE CPU", "ODER VIA AD HOC GEGEN", "EINEN FREUND."),
           ("MEISTERE AUFGABEN", "UND VERBESSERE DEINE", "BESTLEISTUNG.")),
    "IT": ("BATTAGLIA AD HOC", ("BATTAGLIA", "AD HOC"),
           ("SFIDA UN GIOCATORE", "NELLE VICINANZE."),
           ("COMBATTI CONTRO", "LA CPU O UN AMICO", "IN MODALITÀ AD HOC."),
           ("AFFRONTA LE SFIDE", "E SUPERA I TUOI", "RECORD.")),
    "FR": ("COMBAT AD HOC", ("COMBAT", "AD HOC"),
           ("DÉFIE UN JOUEUR", "À PROXIMITÉ EN AD HOC."),
           ("AFFRONTE L'ORDI", "OU UN AMI PROCHE", "EN MODE AD HOC."),
           ("RELÈVE DES DÉFIS", "ET BATS TES PROPRES", "RECORDS.")),
}


class _Font:
    def __init__(self, cpk, name):
        self.glyphs = read_glyphs(cpk.read(name + ".NFH"))
        self.pages = {s.gid: s.pixels() for s in surfaces(cpk.read(name + ".NUT"))}

    def line(self, text, fixed=False):
        # RPRO has 64x64 cells and a black outline. TITEL uses tight UVs,
        # baseline bearings and a separate page for a few special characters.
        layer = Image.new("RGBA", (64 * len(text) + 32, 64))
        pen = 8
        for ch in text:
            if fixed and ch == " ":
                pen += 18
                continue
            g = self.glyphs[ch]
            if ch != " ":
                cell = self.pages[g.gid].crop(g.uv)
                xy = (round(pen + g.bearing_x), 0 if fixed else round(45 - g.bearing_y))
                layer.alpha_composite(cell, xy)
            pen += g.advance + (g.bearing_x - 4 if fixed else 0)
        return layer.crop(layer.getbbox())

    def label(self, size, lines):
        width, height = size
        masks = [self.line(line).getchannel("A") for line in lines]
        # The description atlas has three 56 px rows, including when its last
        # row is blank. Keep the unoccupied space and original AMA alignment.
        rows = 1 if height == 84 else 3
        scale_x = (width - 4) / max(m.width for m in masks)
        scale_y = (height / rows - (4 if rows == 1 else 10)) / max(m.height for m in masks)
        mask = Image.new("L", size)
        for row, m in enumerate(masks):
            w, h = round(m.width * scale_x), round(m.height * scale_y)
            m = m.resize((w, h), Image.Resampling.LANCZOS)
            mask.paste(m, (2, row * (height // rows) + (height // rows - h) // 2))
        out = Image.new("RGBA", size, "white")
        out.putalpha(mask)
        return out

    def logo_word(self, lines, size):
        # Match the slope and blue gradient of the BATTLE layer. Both the
        # white letter faces and black strokes come from RPRO_EB_FUCHI64.
        w, h = size
        out = Image.new("RGBA", size)
        rise = round(0.10 * w)
        line_h = (h - rise - 4) // len(lines)
        for i, line in enumerate(lines):
            text = self.line(line, fixed=True)
            ww = w - 8 if not i else round(w * .85)
            text = text.resize((ww, line_h), Image.Resampling.BICUBIC)
            face = np.asarray(text.getchannel("R"), dtype=np.float32) / 255
            ratio = np.linspace(0, 1, line_h)
            colors = np.array([[173, 220, 255], [137, 199, 255], [30, 144, 240], [10, 112, 218]])
            ramp = np.stack([np.interp(ratio, [0, .28, .63, 1], c) for c in colors.T], axis=1)
            rgb = Image.fromarray((face[:, :, None] * ramp[:, None, :]).astype(np.uint8))
            rgb.putalpha(text.getchannel("A"))
            out.alpha_composite(rgb, (4 if not i else w - ww - 8, 2 + i * line_h))
        return out.transform(size, Image.Transform.AFFINE,
                             (1, 0, 0, rise / w, 1, -rise), Image.Resampling.BICUBIC)


def _logos(bank, font, lines):
    word = font.logo_word(lines, bank[3].pixels().size)
    size = bank[0].pixels().size
    x, y = ((10, 6) if len(lines) == 1 else
            ((size[0] - word.width) // 2, (size[1] - word.height) // 2))
    logo = Image.new("RGBA", size)
    logo.alpha_composite(word, (x, y))
    if len(lines) == 1:
        # UK's BATTLE is animated separately. The other four versions have
        # both lines baked into layer 3 and the full silhouette in layer 4.
        logo.alpha_composite(bank[1].pixels(), (86, 98))
    silhouette = Image.new("RGBA", bank[4].pixels().size, "white")
    if len(lines) == 1:
        alpha = Image.new("L", silhouette.size)
        alpha.paste(word.getchannel("A"), (9, 7))
    else:
        alpha = logo.getchannel("A")
    silhouette.putalpha(alpha.filter(ImageFilter.MaxFilter(11)))
    outlined = Image.new("RGBA", size, "white")
    outlined.putalpha(logo.getchannel("A").filter(ImageFilter.MaxFilter(11)))
    outlined.alpha_composite(logo)
    return {0: outlined, 3: word, 4: silhouette}


def _dxt5(image):
    """Encode these white/blue menu layers as Xbox BC3 with 16-bit word swaps."""
    w, h = image.size
    if w % 4 or h % 4:
        raise ValueError("Unaligned menu layer")
    blocks = np.asarray(image).reshape(h // 4, 4, w // 4, 4, 4)
    blocks = blocks.transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4).astype(np.int32)
    # Alpha palette 255, 0, 219, 182, 146, 109, 73, 36.
    ai = np.array([1, 7, 6, 5, 4, 3, 2, 0], np.uint64)[(blocks[:, :, 3] * 7 + 127) // 255]
    alpha = 255 | ((ai << (3 * np.arange(16, dtype=np.uint64))).sum(1) << 16)
    rgb = blocks[:, :, :3]
    hi, lo = rgb.max(1), rgb.min(1)
    delta = hi - lo
    dist = np.maximum(1, (delta * delta).sum(1))[:, None]
    t = ((rgb - lo[:, None, :]) * delta[:, None, :]).sum(2)
    ci = np.array([1, 3, 2, 0], np.uint64)[(t * 3 + dist // 2) // dist]

    def rgb565(a):
        r, g, b = ((a * [31, 63, 31] + 127) // 255).astype(np.uint64).T
        return (r << 11) | (g << 5) | b

    bits = (ci << (2 * np.arange(16, dtype=np.uint64))).sum(1)
    color = rgb565(hi) | (rgb565(lo) << 16) | (bits << 32)
    return np.stack((alpha, color), axis=1).astype("<u8").view("<u2").byteswap().tobytes()


def _replace(raw, kind, lang, label, title):
    bank = list(surfaces(raw))
    heading, logo, online, versus, trial = LABELS[lang]
    if kind == "UIVNT_TOP":
        layers = _logos(bank, title, logo)
        labels = {7: (heading,), 8: online}
    elif kind == "UIMIN_TOP":
        layers = {}
        labels = {12: versus, 30: trial}
    else:
        raise ValueError(kind)
    for i, text in labels.items():
        layers[i] = label.label((bank[i].width, bank[i].height), text)
    changed = bytearray(raw)
    ranges = []
    pos = 16
    for i, s in enumerate(bank):
        size, length, hdr = struct.unpack_from(">I4xIH", raw, pos)
        if i in layers:
            data = _dxt5(layers[i])
            if s.fmt != 2 or len(s.mips) != 1 or len(data) != length:
                raise ValueError(f"{kind} layer {i} has unexpected NTXR layout")
            start = pos + hdr
            changed[start:start+length] = data
            ranges.append((start, start + length))
        pos += size
    # German KAMPF has the widest combined logo. Use a single compression
    # budget for the three affected layers, retaining the intervening two
    # layers byte-for-byte in the decompressed NUT.
    if kind == "UIVNT_TOP" and lang == "DU":
        ranges[:3] = [(ranges[0][0], ranges[2][1])]
    return bytes(changed), ranges


def _windows(stream, size, ranges):
    """Bounds of whole reverse-LZ tokens covering changed bytes and references.

    After writing a changed sequence, the next 8194 decoded bytes can still
    contain back-references to it. Recode them too, stopping at a token boundary.
    All earlier/later tokens can then stay byte-for-byte identical.
    """
    spans = []
    for left, right in ranges:
        start = max(256, left - 8194)
        if spans and start <= spans[-1][1]:
            start = spans.pop()[0]
        spans.append((start, right))
    data = stream + bytes(8)
    get = struct.Struct(">I").unpack_from
    pos, bit = size, 0
    for left, right in reversed(spans):
        begin = None
        while pos > left:
            if pos <= right and begin is None:
                begin = (pos, bit)
            prev = pos, bit
            token = get(data, bit >> 3)[0] << (bit & 7)
            if token & 0x80000000:
                run = 3 + ((token >> 16) & 3)
                bit += 16
                if run == 6:
                    run += (token >> 13) & 7
                    bit += 3
                    if run == 13:
                        run += (token >> 8) & 31
                        bit += 5
                        if run == 44:
                            n = 255
                            while n == 255:
                                n = (get(data, bit >> 3)[0] >> (24 - (bit & 7))) & 255
                                run += n
                                bit += 8
                pos -= run
            else:
                bit += 9
                pos -= 1
            if pos < right and begin is None:
                begin = prev
        if begin is None or bit > 8 * len(stream):
            raise ValueError("Invalid CRILAYLA patch window")
        yield pos, begin[0], begin[1], bit


def _cost(run):
    if run < 3:
        return 9 * run
    if run < 6:
        return 16
    if run < 13:
        return 19
    if run < 44:
        return 24
    return 32 + 8 * ((run - 44) // 255)


def _tokens(data):
    """Greedy longest matches in the 13-bit window, including repeated runs."""
    i, end = 0, len(data)
    while i < end:
        first = max(0, i - 8194)
        ref = data.rfind(data[i:i+3], first, i) if i + 3 <= end else -1
        if ref < 0:
            yield (i, 1, 0)
            i += 1
            continue
        length = 3
        while True:
            step = 1
            while i + length + step <= end and (
                    data[i+length:i+length+step] == data[ref+length:ref+length+step]):
                length += step
                step *= 2
            while step > 1:
                step //= 2
                if i + length + step <= end and (
                        data[i+length:i+length+step] == data[ref+length:ref+length+step]):
                    length += step
            if i + length == end:
                break
            earlier = data.rfind(data[i:i+length+1], first, ref + length)
            if earlier < 0:
                break
            ref, length = earlier, length + 1
        yield (i, length, i - ref)
        i += length


def _fit(tokens, budget):
    """Spend spare bits on literals so the next unmodified bit starts in place."""
    remaining = budget - sum(_cost(n) for _, n, _ in tokens)
    if remaining < 0:
        raise ValueError(f"Original CRILAYLA slot short by {-remaining} bits")
    drops = {}
    candidates = []
    for i, n, _ in tokens:
        if n < 3:
            continue
        if remaining > 400:
            k = min(n, (remaining - 320) // 9)
            drops[i] = k
            remaining -= 9 * k + _cost(n-k) - _cost(n)
        else:
            candidates.append((i, n))
    # For the last few bits, solve the exact sum. Each match may be replaced
    # by any number of leading literals and a shorter match at the same offset.
    paths = {0: ()}
    for i, n in candidates:
        if remaining in paths:
            break
        old = tuple(paths.items())
        for k in range(1, min(n, remaining // 8 + 4) + 1):
            extra = 9*k + _cost(n-k) - _cost(n)
            if extra > remaining:
                break
            for value, path in old:
                target = value + extra
                if target <= remaining and target not in paths:
                    paths[target] = path + ((i, k),)
    if remaining not in paths:
        raise ValueError(f"Cannot fit CRILAYLA final {remaining} bits")
    drops.update(paths[remaining])
    return drops


def _encode(data, budget, leading):
    tokens = list(_tokens(data))
    drops = _fit(tokens, budget)
    out = bytearray()
    buf, count = 0, leading

    def put(value, width):
        nonlocal buf, count
        buf = (buf << width) | value
        count += width
        while count >= 8:
            count -= 8
            out.append((buf >> count) & 255)
        buf &= (1 << count) - 1

    for i, n, distance in tokens:
        k = drops.get(i, 0)
        if n-k < 3:
            k = n
        for c in data[i:i+k]:
            put(c, 9)
        if k == n:
            continue
        put(8192 + distance - 3, 14)
        run = n - k - 3
        for width in (2, 3, 5):
            top = (1 << width) - 1
            put(min(run, top), width)
            if run < top:
                break
            run -= top
        else:
            while run >= 255:
                put(255, 8)
                run -= 255
            put(run, 8)
    if len(out) * 8 + count != budget + leading:
        raise ValueError("CRILAYLA token alignment mismatch")
    if count:
        put(0, 8 - count)
    return out


def _splice(packed, changed, ranges):
    stream = packed[16:-256][::-1]
    for lo, hi, a, b in _windows(stream, len(changed), ranges):
        start, stop = a // 8, (b + 7) // 8
        out = _encode(changed[lo:hi][::-1], b-a, a % 8)
        out[0] |= stream[start] & (255 << (8 - a % 8))
        out[-1] |= stream[stop-1] & ((1 << (-b % 8)) - 1)
        yield len(packed) - 256 - stop, bytes(reversed(out))
    if changed[:256] != packed[-256:]:
        yield len(packed) - 256, changed[:256]


def patches(cpk: Path) -> list[tuple[int, bytes]]:
    """Build and verify compact overlays. Never open the supplied CPK for writing."""
    archive = Cpk(cpk)
    label = _Font(archive, "PAC/UK/FIX/TITEL")
    title = _Font(archive, "PAC/CMN/CMN/RPRO_EB_FUCHI64_ALPHA")
    result = []
    with archive.path.open("rb") as f:
        for lang in LABELS:
            for kind in ("UIVNT_TOP", "UIMIN_TOP"):
                name = f"PAC/{lang}/FIX/{kind}.NUT"
                e = archive.entries[name]
                f.seek(e.offset)
                packed = f.read(e.packed_size)
                raw = crilayla(packed, e.size)
                changed, ranges = _replace(raw, kind, lang, label, title)
                check = bytearray(packed)
                for off, data in _splice(packed, changed, ranges):
                    check[off:off+len(data)] = data
                    result.append((e.offset + off, data))
                if crilayla(bytes(check), e.size) != changed:
                    raise ValueError(f"Overlay verification failed at {name}")
    result.sort()
    if any(off + len(data) > next_off
           for (off, data), (next_off, _) in zip(result, result[1:])):
        raise ValueError("Overlapping PAL menu overlays")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Verify the PAL Ad Hoc menu artwork in memory")
    parser.add_argument("cpk", type=Path, help="LONG2DATA_EU.CPK")
    args = parser.parse_args()
    spans = patches(args.cpk)
    for locale, (heading, *_) in LABELS.items():
        print(locale, heading)
    print(len(spans), "verified spans,", sum(len(data) for _, data in spans), "bytes")
