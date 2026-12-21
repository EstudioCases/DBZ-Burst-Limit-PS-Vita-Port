"""Compact Arena 159 BVG2 actors while keeping all selectable poses bit-exact."""
import argparse
from pathlib import Path
from struct import Struct, iter_unpack

HEADER = Struct('<4s7I')
LOGICAL = 376
MAP = Struct(f'<{LOGICAL}H')
NONE = 0xffff
# Zero-based offsets from fighter_frames.h. In combat.inc, act() leaves
# STRIKE and HEAVY before t=24 and t=36 respectively. pose() caps GUARD at
# 12. BURST leaves at t=17. update() sets FALL at t=0, game.end=1 and
# stops at game.end=75, so the very last displayed FALL index is 74//2=37.
# Pauses and hit-stop do not advance t. Training never reaches FALL.
# 375 is the closing sample after the last clip, never selected by pose().
UNREACHABLE = frozenset((*range(72, 74), *range(110, 113), *range(148, 157),
                         174, 253, 254, 375))
REACHABLE = tuple(i for i in range(LOGICAL) if i not in UNREACHABLE)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate_table(table, count):
    """Enforce first-use order, complete coverage and exact omission mask."""
    require(len(table) == LOGICAL and 0 < count <= len(REACHABLE), 'BVG3 count')
    seen = 0
    for i, index in enumerate(table):
        if i in UNREACHABLE:
            require(index == NONE, f'BVG3 unexpected frame {i}')
        else:
            require(index < count and index <= seen, f'BVG3 index {i} -> {index}')
            if index == seen:
                seen += 1
    require(seen == count, 'Unreferenced BVG3 frame')


def layout(header, size):
    tag, nv, ni, nf, w, h, rw, rh = header
    require(tag in (b'BVG1', b'BVG2', b'BVG3'), 'Unknown BVG layout')
    require(0 < nv <= 65535 and 0 < ni <= 524288 and ni % 3 == 0, 'Mesh dimensions')
    require(all(0 < x <= 4096 for x in (w, h, rw, rh)) and not ((w | rw) & 7), 'Map dimensions')
    require(tag == b'BVG1' or (w, h) == (2048, 2048), 'UBC3 dimensions')
    compressed = tag == b'BVG3'
    require(0 < nf <= len(REACHABLE) if compressed else nf == LOGICAL, 'Pose count')
    stride = 12 * nv
    require(stride * (1 + nf) <= 64 << 20, 'Pose buffer too large')
    indices = HEADER.size + (MAP.size if compressed else 0) + w*h*(4 if tag == b'BVG1' else 1) + rw*rh*4
    first = indices + 2*ni + stride
    require(size == first + nf*stride, 'Truncated or oversized BVG file')
    return indices, first, stride


def validate_file(path):
    with path.open('rb') as f:
        header = HEADER.unpack(f.read(HEADER.size))
        indices, _, _ = layout(header, path.stat().st_size)
        if header[0] == b'BVG3':
            validate_table(MAP.unpack(f.read(MAP.size)), header[3])
        f.seek(indices)
        require(all(v < header[1] for v, in iter_unpack('<H', f.read(2*header[2]))), 'Vertex index')
    return header


def verify(ref, path):
    dst = memoryview(path.read_bytes())
    original = HEADER.unpack_from(ref)
    header = HEADER.unpack_from(dst)
    _, a, stride = layout(original, len(ref))
    _, b, _ = layout(header, len(dst))
    require(header == (b'BVG3', *original[1:3], header[3], *original[4:]), 'Changed actor layout')
    table = MAP.unpack_from(dst, HEADER.size)
    validate_table(table, header[3])
    require(ref[HEADER.size:a] == dst[HEADER.size + MAP.size:b], 'Changed maps, indices or UV')
    for i in REACHABLE:
        j = table[i]
        require(ref[a+i*stride:a+(i+1)*stride] == dst[b+j*stride:b+(j+1)*stride],
                f'Changed geometry at pose {i}')
    return header[3], len(dst)


def convert(src, dst, check):
    original = validate_file(src)
    require(original[0] == b'BVG2', f'Expected unmodified BVG2 at {src}')
    ref = memoryview(src.read_bytes())
    _, base, stride = layout(original, len(ref))
    if check:
        count, size = verify(ref, dst)
    else:
        frames = {}
        logical = [NONE] * LOGICAL
        for i in REACHABLE:
            # Hash collisions still require an exact comparison of every
            # packed byte, including half-float signed zeros and normals.
            pose = ref[base+i*stride:base+(i+1)*stride]
            logical[i] = frames.setdefault(pose, len(frames))
        stage = dst.with_suffix('.bvg.tmp')
        try:
            with stage.open('xb') as f:
                f.write(HEADER.pack(b'BVG3', *original[1:3], len(frames), *original[4:]))
                f.write(MAP.pack(*logical))
                f.write(ref[HEADER.size:base])
                for pose in frames:
                    f.write(pose)
            count, size = verify(ref, stage)
            stage.replace(dst)
        except FileExistsError:
            raise
        except BaseException:
            stage.unlink(missing_ok=True)
            raise
    print(f'{src.name} {count}/{len(REACHABLE)} physical/reachable, {len(ref)-size} bytes saved', flush=True)
    return len(ref), size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Directory containing fighter0.bvg through fighter20.bvg in BVG2')
    parser.add_argument('dest', type=Path, help='Separate BVG3 directory')
    parser.add_argument('--check', action='store_true', help='Compare existing files without writing')
    args = parser.parse_args()
    require(args.source.resolve() != args.dest.resolve(), 'Keep full BVG2 data in a separate directory')
    if not args.check:
        args.dest.mkdir(exist_ok=True, parents=True)
    totals = [convert(args.source / f'fighter{i}.bvg', args.dest / f'fighter{i}.bvg', args.check) for i in range(21)]
    before, after = map(sum, zip(*totals))
    print(f'Checked {len(REACHABLE)*len(totals)} logical poses. {before} -> {after} bytes, saved {before-after} ({100*(1-after/before):.3f}%)')


if __name__ == '__main__':
    main()
