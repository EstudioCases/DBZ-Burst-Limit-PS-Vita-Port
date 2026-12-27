"""Add PAL actions reached by a confirmed contact but absent from the BCM tree.
The original UAM1 table stays valid for every other fighter and form.
"""
from pathlib import Path
import argparse, csv, functools, os, struct, tempfile

ROOT=Path(__file__).resolve().parents[1]
# The continuation chooses its own ground/air slot. A single slot is shared.
LINKS={'18G':{1361:1873}, 'CEL':{1301:1813,1303:1815,1304:1816}, 'TRX':{1301:1813,1361:1873}, 'GHS':{1301:1813},
       'GNY':{1301:1301,1306:1306}, 'SBM':{1370:1882,1371:1883}}

def source(cp,actor,override=None):
    from combo_motion import MotionBank, BODY_RECORD, amb_records, read_actions
    from pack_ki206 import origins
    from projectiles import profiles
    code=actor[2:]
    stem=f'PAC/CMN/CH/{actor}/{actor}'
    raw=cp.read(stem+'M0.AMB')
    hand=cp.read(stem+'M1.AMB')
    bank=MotionBank(raw,BODY_RECORD.get(actor,12))
    hands=[MotionBank(hand,i) for i in range(2)]
    for b in [bank,*hands]:b.clip=functools.lru_cache(maxsize=32)(b.clip)
    bsk=next(b for key,_,b in amb_records(raw) if key==4)
    act=read_actions(bsk)
    moves=dict(LINKS[code] if override is None else override)
    moves.update({k:k for k in list(moves.values())})
    for s in moves:
        assert act[s].bank==2 and (override is not None or act[s].extra_motions[1]==-1),(code,s)
    extra=origins(moves,act,profiles(cp,actor))
    for k in moves:extra.setdefault(k,[])
    return bsk,act,bank,hands,moves,dict.fromkeys(moves,0),extra,(bank,act)


def write_bank(archive, target, make_input, *, rush=False):
    from combo_motion import ACTORS, Cpk
    from ult_motion216 import compile_row

    cp = Cpk(archive)
    with (ROOT / 'tests/models.tsv').open(encoding='ascii') as f:
        models = list(csv.DictReader(f, delimiter='\t'))
    if len(models) != 58 or len(ACTORS) != 21:
        raise ValueError('Unexpected PAL model count')
    # Body data only. Slot descriptors and dispatch tables are compiled
    # into the ARM module. Absent models have a zero-length interval.
    buf = bytearray(244)
    offsets = [len(buf)]
    prepared = {}
    out = ROOT / 'build/bank' / target
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        for i, model in enumerate(models):
            actor = int(model['actor'])
            name = ACTORS[actor]
            if i != int(model['model']) or name != model['name']:
                raise ValueError('Unexpected PAL model order')
            if rush or name[2:] in LINKS:
                if actor not in prepared:
                    prepared[actor] = make_input(cp, name)
                data, count, rows = compile_row(cp, prepared[actor], model, tmp,
                                                linked=not rush, rush=rush)
                mid, _, joints, slots, samples, poses = struct.unpack_from('<6I', data)
                if (mid != i or slots != len(rows) or samples < poses or
                        samples != sum(r[6] for r in rows) or
                        len(data) != 24 + 16 * slots + samples * 32 + poses * (240 + 48 * joints)):
                    raise ValueError(f'Bad motion block for model {i}')
                if rush and (slots != 2 or poses != count):
                    raise ValueError(f'Bad rush block for model {i}')
                buf.extend(data)
            offsets.append(len(buf))
    struct.pack_into('<4s60I', buf, 0, b'UAM1', 58, *offsets)
    out.write_bytes(buf)
    print(out.name, len(buf), 'bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    write_bank(parser.parse_args().archive, 'links227.amv', source)
