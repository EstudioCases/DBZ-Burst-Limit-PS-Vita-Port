"""Build the native title from the PAL CPK, including the five START strings."""
from pathlib import Path
import argparse

if __package__:
    from .pack_ui import Cpk, Sequence, OutlinedFont, load_ui, read_texts, pack
else:
    from pack_ui import Cpk, Sequence, OutlinedFont, load_ui, read_texts, pack

LANG = ('SP', 'UK', 'DU', 'FR', 'IT')


def layers(cpk, name, roots, frame, language='SP'):
    """Return a layer list usable with Sequence.add for a menu or title."""
    ama, bank = load_ui(cpk, name, language)
    return [(name, bank, ama.sample(root, frame)) for root in roots]


def export(cpk, data):
    scene = pack(cpk, data/'title.blu', scene='title')
    if len(scene.frames) != 361:
        raise ValueError('Unexpected PAL title duration')
    prompt = Sequence()
    font = OutlinedFont(cpk)
    for lang in LANG:
        fg, _ = load_ui(cpk, 'UICMN_TTELG', lang)
        anchor, = fg.sample(1, 391)
        # Match the 60 samples used by title_draw on Vita.
        for i in range(60):
            q, = fg.sample(1, 361+i)
            a = i/30 if i <= 30 else (59-i)/29
            if q.xy != anchor.xy or abs(q.rgba[3]-a) > 1e-6:
                raise ValueError('Unexpected START animation')
        text = read_texts(cpk.read(f'PAC/{lang}/FIX/LONG2_MENUCOMMON.BIN'))[10]
        prompt.add([('RPRO', font.bank, font.line(text, anchor))])
        print(lang, ascii(text))
    prompt.write(data/'title_start.blu')
    for s in (scene, prompt):
        print(len(s.frames), 'frames,', len(s.regions), 'regions,',
              len(s.draws), 'commands,', len(s.indices), 'indices')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--out', type=Path, default=Path(__file__).resolve().parents[1]/'build/data')
    args = parser.parse_args()
    export(Cpk(args.archive), args.out)
