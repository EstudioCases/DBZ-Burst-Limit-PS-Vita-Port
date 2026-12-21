"""Original PAL fighter loadout text and texture sources. No glyph rendering."""
from catalogue import lookup
from pathlib import Path
import struct
from ui import Ama, read_texts
from ntxr import surfaces
CODES=['GOK', 'GHS', 'GHM', 'VGT', 'KLL', 'TRX', 'PIC', 'TSH', 'YMC', 'RAD', 'NAP', 'GNY', 'RCM', 'FRZ', '16G', '17G', '18G', 'CEL', 'SBM', 'BRL', 'BDK']
ACTORS=('BCGOK', 'BCVGT', 'BCPIC', 'BCTRX', 'BC18G', 'BCKLL', 'BC16G', 'BC17G', 'BCBDK', 'BCBRL', 'BCCEL', 'BCFRZ', 'BCGHM', 'BCGHS', 'BCGNY', 'BCNAP', 'BCRAD', 'BCRCM', 'BCSBM', 'BCTSH', 'BCYMC')

LANG = ('SP', 'UK', 'DU', 'FR', 'IT')
ACTOR_ID = tuple(CODES.index(actor[2:]) for actor in ACTORS)
FACS = 'PAC/CMN/FIX/UICMN_FACS.NUT'
DRAM = 'PAC/CMN/FIX/UICHS_DRAM.NUT'
WINDOW = 'PAC/{}/FIX/UICMN_WINDOW.NUT'
# Texel rectangles, exclusive x1,y1. No half-texel correction here.
UV = {
    'ki': (0, 0, 92, 44),
    'portrait': (0, 0, 222, 52),
    'piece': (0, 48, 456, 92),
    'piece_sel': (0, 0, 456, 44),
    'counter': (2, 98, 18, 118),
    'ok': (70, 48, 290, 92),
    'ok_sel': (70, 0, 290, 44),
    'ally': (0, 194, 456, 248),
    'ally_sel': (0, 136, 456, 190),
    'scroll_top': (0, 0, 9, 10),
    'scroll_body': (0, 10, 9, 18),
    'scroll_end': (0, 55, 9, 64),
    'scroll_thumb': (10, 0, 22, 64),
    'arrow': (0, 0, 80, 48),
    'icon': (0, 0, 32, 32),
}

def _validate(lang):
    if lang not in LANG:
        raise ValueError(f'Unsupported language: {lang}')

def _portraits(cpk):
    ama = Ama(cpk.read('PAC/CMN/FIX/_UICMN_FACS.AMA'))
    slots = []
    for i in range(len(ama.roots)):
        q, = ama.sample(i, 0)
        if q.uv != UV['portrait']:
            raise ValueError(f'Unsupported portrait UV for actor {i}')
        slots.append(q.slot)
    if sorted(slots) != list(range(27)):
        raise ValueError('Bad UICMN_FACS table')
    return tuple(slots)

def load_words(cpk, pal, lang):
    """Return PAL arrays by raw index, and views in the port's actor order.

    moves[actor][menu_row] = (PROPERNOUN index, BCM slot, ki bars, exact text)
    actors[actor] = MENUCOMMON label, portraits[actor] = FACS texture slot
    """
    _validate(lang)
    result = {}
    for key, bank in (('proper', 'PROPERNOUN'), ('vs', 'VS_COM'),
                      ('drama', 'DRAMAPIECE'), ('menu', 'MENUCOMMON')):
        result[key] = read_texts(cpk.read(f'PAC/{lang}/FIX/LONG2_{bank}.BIN'))

    labels=tuple(range(48,69))
    portrait = _portraits(cpk)
    result['actors'] = tuple(result['menu'][labels[j]] for j in ACTOR_ID)
    result['portraits'] = tuple(portrait[j] for j in ACTOR_ID)
    result['actor_ids'] = ACTOR_ID
    result['actor_names'] = tuple(labels[j] for j in ACTOR_ID)
    result['portrait_slots'] = portrait
    moves = []
    for rows in lookup('skills'):
        moves.append(tuple((name,slot,ki,result['proper'][name]) for name,slot,ki in rows))
    result['moves'] = tuple(moves)
    return result

def load_surfaces(cpk, lang):
    """Return NTXR objects by key. All but window_20 are BC3 / DXT5.
    UICMN_FACS keys use texture IDs, not PAL character IDs.
    """
    _validate(lang)
    sheet, ki = surfaces(cpk.read(DRAM))
    result = {'sheet': sheet, 'ki': ki}
    for prefix, src, count in (('window', WINDOW.format(lang), 26),
                               ('portrait', FACS, 27)):
        tiles = tuple(surfaces(cpk.read(src)))
        if len(tiles) != count:
            raise ValueError(f'Bad texture count in {src}')
        result.update((f'{prefix}_{i}', q) for i, q in enumerate(tiles))
    for key, q in result.items():
        if key == 'window_20':
            if q.fmt != 19:
                raise ValueError(f'Unexpected format in {key}')
        elif q.fmt != 2 or len(q.mips[0]) != q.width * q.height:
            raise ValueError(f'Unexpected BC3 data in {key}')
    return result

def load_images(cpk, lang):
    """RGBA (unatlased PIL images), same keys as load_surfaces."""
    return {key: q.pixels().convert('RGBA')
            for key, q in load_surfaces(cpk, lang).items()}
