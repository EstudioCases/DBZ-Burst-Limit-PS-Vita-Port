"""Pack PAL character equipment assets and original font metrics for GXM."""
from pathlib import Path
import numpy as np
from cpk import Cpk
from front import LANG
from load_words199 import load_words,load_surfaces
from ntxr import surfaces
from ui import read_glyphs,OutlinedFont
from pack_select import place
from portraits import morton
ROOT=Path(__file__).resolve().parents[1]
def build(path,pal,header,bank):
    cp=Cpk(path)
    words=[load_words(cp,None,lang) for lang in LANG]
    keys=['sheet','ki']+['window_%d'%n for n in list(range(20))+[22,23]]+['portrait_%d'%n for n in range(27)]
    planes=load_surfaces(cp,'SP')
    tiles=[planes[k] for k in keys]+list(surfaces(cp.read('PAC/UK/FIX/TITEL.NUT')))
    locations=place({i:(q.width,q.height) for i,q in enumerate(tiles)},2048,1024)
    dst=np.zeros((256,512,16),np.uint8)
    def row(q):return '{'+','.join(map(str,q))+'}'
    defs=['/* Automatically rebuilt by picker199.py from PAL NUT, NFH and LONG2. */',
          'static const unsigned short pkCell[][4]={']
    for i,q in enumerate(tiles):
        assert q.fmt==2
        x,y,w,h=locations[i]
        dst[y//4:(y+h)//4,x//4:(x+w)//4]=np.frombuffer(q.mips[0],np.uint8).reshape(h//4,w//4,16)
        defs.append(row((x,y,w,h))+',')
    defs+=['};','static const unsigned char pkFace[21]='+row(words[0]['portraits'])+';']
    glyphs=OutlinedFont(cp,40).glyphs
    codes={ch:ord(ch) for ch in glyphs if ord(ch)<127}
    codes.update({ch:i+128 for i,ch in enumerate(sorted(set(glyphs)-set(codes)))})
    codes[' ']=32
    title=read_glyphs(cp.read('PAC/UK/FIX/TITEL.NFH'))
    def clean(s):
        return s.translate(str.maketrans({'　':' ','？':'?','’':"'",'…':'...','œ':'oe','–':'-',' ':' ','＆':'&','＋':'+','！':'!','：':':','‐':'-','‘':"'",'％':'%','×':'x','○':'O'}))
    missing=set()
    def string(s):
        txt=clean(s.replace('\n',' ').strip())
        missing.update(set(txt)-codes.keys())
        return '"'+''.join(c if ' '<=c<'\x7f' and c not in '\\"?' else '\\%03o'%codes.get(c,63) for c in txt)+'"'
    def lines(s):
        words=s.split('\n')
        return row([string(words[0]),string(' '.join(words[1:]))])
    def table(t,n,rows):
        defs.extend(['static const '+t+' '+n+'={',',\n'.join(rows),'};'])
    table('char *const','pkWords[5][16]',(row([string(w['vs'][k]) for k in [17,21,26,20,24,25,27,32,35,33]]+
        [string(w['menu'][k]) for k in [14,12,13]]+[string(w['vs'][28].split('●')[3]),string(w['vs'][28].split('●')[4]),string(w['vs'][31].split('●')[-1])]) for w in words))
    table('char *const','pkActors[5][21]',(row(map(string,w['actors'])) for w in words))
    table('char *const','pkMoves[5][21][3][2]',(row(row(lines(m[-1]) for m in moves) for moves in w['moves']) for w in words))
    table('char *const','pkDrama[5][801][2]',(row(map(lines,w['drama'])) for w in words))
    entries=[[0]*8 for _ in range(256)]
    for w in words:
        for i in [17,21,26,33]:
            for c in clean(w['vs'][i]):
                g=title.get(c)
                if g is None:
                    if c==' ':entries[32][-1]=12;continue
                    raise KeyError(c)
                entries[codes[c]]=[([s.gid for s in tiles[-2:]].index(g.gid)),*g.uv,int(g.bearing_x),int(g.bearing_y),int(g.advance)]
    entries[32][-1]=14
    table('short','pkGlyph[256][8]',map(row,entries))
    print('chars',missing,'space',entries[32],'vs',[(w['vs'][28]) for w in words])
    header.write_text('\n'.join(defs)+'\n','ascii')
    bank.write_bytes(morton(dst))
if __name__=='__main__':
    import sys
    build(Path(sys.argv[1]),None,ROOT/'vita/picker199.h',ROOT/'build/data/picker199.pal')
