"""Bake the battle UI from the PAL NUT/AMA, NFH and BIN assets."""
from pathlib import Path
import argparse
import numpy as np
from PIL import Image
from ui import Cpk, OutlinedFont, load_ui, read_texts

ROOT = Path(__file__).resolve().parents[1]
LANG = ('SP', 'UK', 'DU', 'FR', 'IT')
PAL_ID = (0, 3, 6, 5, 16, 4, 14, 15, 20, 19, 17, 13, 2, 1, 11, 10, 9, 12, 18, 7, 8)
W, H = 1024, 576


def text_tile(font, pages, text):
    # PAL RPRO, original outline and glyph widths. The battle window is
    # 30 logical pixels high. Resample once, keep the full glyph alpha.
    im = Image.new("RGBA", (640,40))
    pen = 5
    for ch in text:
        if ch == " ":
            pen += 10
            continue
        g = font.glyphs[ch]
        im.alpha_composite(pages[g.gid].crop(g.uv), (round(pen+g.bearing_x),0))
        pen += g.bearing_x+g.advance-2
    l,_,r,_ = im.getbbox()
    return im.crop((l,0,r,40))


def pack(tiles):
    atlas=Image.new("RGBA",(W,H))
    slots=[None]*len(tiles)
    # First-fit shelves with duplicate edge texels for the linear sampler.
    shelves=[]
    h=0
    for i,(_,src) in sorted(enumerate(tiles),key=lambda x:-x[1][1].height):
        ww,hh=src.width+4,src.height+4
        for shelf in shelves:
            if shelf[1]+ww<=W and shelf[2]>=hh:
                break
        else:
            shelf=[h,0,hh]
            shelves.append(shelf)
            h+=hh
        if h>H or ww>W:
            raise ValueError(f'Atlas overflow {h}')
        x,y=shelf[1]+2,shelf[0]+2
        atlas.paste(Image.fromarray(np.pad(np.asarray(src),((1,1),(1,1),(0,0)),mode='edge')),(x-1,y-1))
        slots[i]=(x,y,src.width,src.height)
        shelf[1]+=ww
    return atlas,slots,h


def locale(cpk, lang, font, pages):
    tiles=[]
    def add(key,src):
        tiles.append(('BT_'+key,src))
    _,f=load_ui(cpk,'BUCPT_FRAME',lang)
    ki,k=load_ui(cpk,'BUCPT_CONTA',lang)
    for i in range(16):add('PIECE'+str(i),f[9+i].pixels())
    add('BORDER',f[0].pixels())
    add('HEALTH',f[6].pixels())
    add('PIP',f[7].pixels())
    add('SMALL',f[8].pixels().crop((0,16,105,32)))
    add('SMALL_FILL',f[8].pixels().crop((0,0,105,16)))
    add('DOT',f[25].pixels().crop((0,0,10,10)))
    add('DOT_FILL',f[25].pixels().crop((12,0,20,11)))
    add('DRAGON',k[0].pixels())
    add('ORB',k[3].pixels().crop((0,0,70,70)))
    add('GLASS',k[1].pixels())
    ki_strip=k[2].pixels()
    for i,q in enumerate(ki.sample(6,80)[1:11]):
        add(('SEG' if i<5 else 'ENERGY')+str(i%5),ki_strip.crop(q.uv))

    clock,t=load_ui(cpk,'BUCPT_TIME',lang)
    # Use the original texture sheet. U has distinct offsets for a 1
    # depending on which digit it occupies (units, tens, hundreds).
    add('TIME', t[0].pixels())
    sequence=[]
    for tick in range(600):
        q,=[q for q in clock.sample(0,tick/60.) if q.rgba[3]>0.]
        assert q.tint[0]==1 and q.tint[2]==0 and abs(q.tint[3]-50/255.)<.00001
        vals=[round(255*c) for c in (*q.rgba[:3],q.tint[1])]
        sequence.append(sum(v<<(i*8) for i,v in enumerate(vals)))
    for sec in (*range(181),1000):
        active=[q for q in clock.sample(0,sec) if q.rgba[3]>0.]
        assert len(active)==(1 if sec==1000 else len(str(sec)))
        if sec!=1000:
            numbers=[int(q.uv[0]+32)//64+(5 if q.uv[1] else 0) for q in active]
            assert (numbers[0]*10+numbers[1]+(100 if sec>=100 else 0) if sec>9 else numbers[0])==sec
    add('WHITE',Image.new("RGBA",(1,1),"white"))

    _,c=load_ui(cpk,'BUFNT_COMBO',lang)
    combo=c[0].pixels()
    for i in range(10):
        x,y=i%5*32,i//5*32
        add('HIT'+str(i),combo.crop((x,y,x+32,y+32)))
    for key,box in [('HITS',(178,0,320,32)),('DAMAGE',(259,64,384,96)),('FIRST',(0,65,246,95))]:
        part=combo.crop(box)
        add(key,part.crop(part.getbbox()))
    text=read_texts(cpk.read(f'PAC/{lang}/FIX/LONG2_MENUCOMMON.BIN'))
    for i,j in enumerate(PAL_ID):
        add('NAME'+str(i),text_tile(font,pages,text[48+j]))

    return tiles,sequence


def bake(path):
    cpk=Cpk(path)
    font=OutlinedFont(cpk,40)
    pages={s.gid:s.pixels() for s in font.bank}
    coords=[]
    cues=[]
    out=ROOT/'build/data'
    out.mkdir(parents=True,exist_ok=True)
    for i,lang in enumerate(LANG):
        sprites,sequence=locale(cpk,lang,font,pages)
        atlas,layout,height=pack(sprites)
        assert (W,H)==(1024,576) and layout[36]==(2,2,320,192) and sprites[36][0]=="BT_TIME"  # hud_f.cg
        (out/f'battle{i}.rgba').write_bytes(atlas.tobytes())
        print(lang,len(sprites),'tiles',height,'rows')
        coords.append(layout)
        cues.append(sequence)
    def row(values):
        return '{'+','.join(map(str,values))+'}'
    lines=['/* Generated from PAL by tools/battle.py. Locale order matches words. */',
           f'enum {{ BT_W={W},BT_H={H} }};',
           'enum {'+', '.join(k for k,_ in sprites)+',BT_COUNT};',
           'typedef struct {short x,y,w,h;} BattleTile;',
           'static const BattleTile battleRects[5][BT_COUNT]={']
    for bank in coords:
        lines.append('{'+','.join(row(t) for t in bank)+'},')
    assert all(seq==cues[0] for seq in cues)
    lines+=['};','static const unsigned battleWarning[600]={']
    for i in range(0,600,10):
        lines.append('    '+','.join('0x%08xu'%c for c in cues[0][i:i+10])+',')
    lines+=['};','']
    (ROOT/'vita/battle_tiles.inc').write_text('\n'.join(lines),'ascii')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    bake(parser.parse_args().archive)
