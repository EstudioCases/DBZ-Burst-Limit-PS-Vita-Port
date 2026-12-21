"""UITRI_MODE, LONG2 Trial labels and multiline help. Uses the RPRO mapping of front_letters.py."""
from ui import Cpk,load_ui,read_texts,OutlinedFont
from front import LANG
from PIL import Image
from pathlib import Path
import sys
def build(cp,header,bank):
    glyphs=OutlinedFont(cp,40).glyphs
    codes={k:ord(k)for k in glyphs if ord(k)<127}
    codes.update({k:i+128 for i,k in enumerate(sorted(set(glyphs)-set(codes)))})
    codes[' ']=32
    def encoded(s):
        s=s.strip().replace('\u3000',' ').replace('\u2019',"'").replace('\u0153','oe').replace('\uff1f','?').replace('\u2026','...')
        return '"'+''.join(chr(x) if 32<=x<=126 and x not in (34,92) else '\\%03o'%x for x in (codes[c] for c in s))+'"'
    widths=[]
    lines=['/* PAL UITRI_MODE, LONG2_Trial. Generated with trial_ui.py. */','static const char *const trText[5][3][45]={']
    with bank.open('wb') as out:
        for lang in LANG:
            _,tex=load_ui(cp,'UITRI_MODE',lang)
            atlas=Image.new('RGBA',(2048,512))
            atlas.paste(tex[0].pixels(),(0,0))
            atlas.paste(tex[1].pixels(),(0,404))
            lines.append('{ /* '+lang+' */')
            sizes=[]
            for j,key in enumerate(('SURVIVAL','TIME_ATTACK','BATTLE_POINT')):
                im=tex[4-j].pixels()
                assert im.width<920 and im.height<=80
                atlas.paste(im,(1100,84*j))
                sizes.extend(im.size)
                txt=read_texts(cp.read(f'PAC/{lang}/FIX/LONG2_TRIAL_{key}.BIN'))
                cells=[txt[10],txt[11],txt[13],*(txt[20:23] if j else ['']*3)]
                cells.extend([*txt[29:32],''] if j else txt[19:23])
                for i in [14,15,24,25,26]:
                    row=txt[i].splitlines() if j or i<24 else []
                    assert len(row)<=5
                    cells.extend(row+['']*(5-len(row)))
                cells.append(txt[23] if not j else txt[19])
                cells.extend(txt[108:111] if j else [txt[96]]*3)
                cells.extend([txt[62 if j else 53],txt[107 if j else 99].replace('\u25cf',''),txt[36 if j else 27],txt[105 if j else 97],txt[106 if j else 98]])
                cells.append(txt[35 if j else 26].split('\u25cf')[-2])
                assert len(cells)==45
                lines.append('{'+','.join(map(encoded,cells))+'},')
            out.write(atlas.tobytes())
            widths.append(sizes)
            lines.append('},')
    lines+=['};','static const unsigned short trTitle[5][6]={'+','.join('{%d,%d,%d,%d,%d,%d}'%tuple(x)for x in widths)+'};','']
    header.write_text('\n'.join(lines),'ascii')
if __name__=='__main__':build(Cpk(Path(sys.argv[1])),Path(sys.argv[2]),Path(sys.argv[3]))
