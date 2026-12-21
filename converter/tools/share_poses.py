"""Share five byte-identical PAL pose streams after running model_tables.py."""
from pathlib import Path
import argparse
if __package__:
    from . import posebank as bank
else:
    import posebank as bank

PAIRS = {
    'form0_1': 'fighter0',
    'form0_21': 'form0_20',
    'form0_31': 'form0_30',
    'form11_21': 'form11_1',
    'form11_24': 'form11_4',
}
DATA = Path(__file__).resolve().parents[1] / 'build/data'


def inspect(path, base, check_poses):
    donor = bank.validate_file(base)
    bank.require(donor[0] == b'BVG3', f'{base.name} must contain all poses')
    with path.open('rb') as current, base.open('rb') as original:
        header = bank.HEADER.unpack(current.read(bank.HEADER.size))
        magic, nv, ni, nf = header[:4]
        bank.require(magic in (b'BVG3', b'BVG4') and header[1:4] == donor[1:4],
                     f'{path.name} incompatible with {base.name}')
        amount = 12 * nv * nf
        full_size = path.stat().st_size + (amount if magic == b'BVG4' else 0)
        idx, pos, _ = bank.layout((b'BVG3', *header[1:]), full_size)
        src_idx, src_pos, _ = bank.layout(donor, base.stat().st_size)
        original.seek(bank.HEADER.size)
        bank.require(current.read(bank.MAP.size) == original.read(bank.MAP.size),
                     f'{path.name} frame map mismatch')
        current.seek(idx)
        original.seek(src_idx)
        bank.require(current.read(ni*2) == original.read(ni*2),
                     f'{path.name} index buffer mismatch')
        if magic == b'BVG3' and check_poses:
            current.seek(pos)
            original.seek(src_pos)
            left = amount
            while left:
                n = min(left, 1024*1024)
                block = current.read(n)
                bank.require(len(block) == n and block == original.read(n),
                             f'{path.name} pose bytes differ from {base.name}')
                left -= n
    return header, pos, amount


def validate_file(path):
    if path.stem not in PAIRS:
        return bank.validate_file(path)
    base = path.with_name(PAIRS[path.stem] + '.bvg')
    return inspect(path, base, True)[0]


def run(folder, check=False):
    # Check every pair before modifying the first file. Each prefix stays
    # at its original file offset, even where the texture sizes differ.
    work = []
    for stem, source in PAIRS.items():
        path = folder / (stem + '.bvg')
        base = folder / (source + '.bvg')
        header, pos, amount = inspect(path, base, True)
        work.append((path, base, header, pos, amount))
    total = 0
    for path, base, header, pos, amount in work:
        if header[0] == b'BVG3' and not check:
            with path.open('r+b') as out:
                bank.require(out.read(bank.HEADER.size) == bank.HEADER.pack(*header),
                             f'{path.name} changed during conversion')
                out.seek(0)
                out.write(b'BVG4')
                out.truncate(pos)
            inspect(path, base, False)
        print(f'{path.name} -> {base.name} {amount} bytes', flush=True)
        total += amount
    print(f'{len(work)} checked pairs, {total} shared bytes')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check', action='store_true', help='Validate without modifying files')
    run(DATA, cli.parse_args().check)
