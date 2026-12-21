"""Anuncios de combate BUFNT_CUTIN de la copia PAL."""
from pathlib import Path
from bisect import bisect_right
import argparse
import struct
import numpy as np
from cpk import Cpk
from portraits import morton
from ui import load_ui

ROOT = Path(__file__).resolve().parents[1]
LANG = ('SP','UK','DU','FR','IT')
SIZE = 2048
# Posición de la primera muestra de cada NUT. Sin rotar, reducir o volver a
# comprimir. Cada rectángulo lleva un margen exterior de un bloque DXT5.
# La partición en italiano (ocupación 92,08%) difiere de los otros idiomas.
ORIGIN = (
 ((716,1368),(1388,1264),(968,952),(700,1764),(1092,4),(4,4),(4,464),(700,1568),(1372,1764),(4,1368),
  (1388,1512),(4,1568),(996,704),(4,852),(4,672),(1036,464),(4,184),(4,324),(4,1040),(1092,208)),
 ((592,1712),(1444,1596),(796,1020),(1444,1336),(1020,572),(1092,236),(4,772),(4,1228),(4,1424),(4,1612),
  (4,1804),(748,1336),(832,776),(4,572),(4,368),(1092,4),(4,4),(4,188),(1580,1020),(4,992)),
 ((1400,1840),(796,1624),(4,1260),(796,1348),(1036,684),(4,888),(4,684),(1036,912),(4,1068),(4,1824),
  (1400,1624),(1092,248),(972,1104),(4,4),(4,184),(1092,4),(4,356),(4,520),(1380,1348),(4,1588)),
 ((1512,916),(4,1820),(4,4),(764,1560),(972,4),(1092,208),(4,1160),(1092,728),(4,1368),(4,1560),
  (1132,1820),(4,756),(700,916),(4,304),(560,1820),(1092,496),(4,476),(4,616),(1348,1396),(840,1160),(1632,1108)),
 ((1500,192),(1264,832),(4,4),(1092,1552),(1092,1320),(4,1076),(4,1288),(968,4),(4,336),(1264,640),
  (968,192),(4,540),(1092,1076),(4,1664),(4,1852),(1076,1812),(4,1524),(4,916),(700,640),(760,404),(1552,384))
)
FREQUENCY = (99,98,92,42,121,121,121,301,301,301,301,121,121,181,181,301,301,301)
CALLS = (2,3,4,5,6,7,8,9,17,11,12,13,14,15,16,10)

def remap(block, dx, dy):
    # Extensión CLAMP. Duplicar el índice de los texeles de borde tanto en
    # la tabla de 3 bits de alfa como en la de 2 bits de color.
    out = bytearray(block)
    for start,length,bits in ((2,6,3),(12,4,2)):
        indices = int.from_bytes(out[start:start+length], 'little')
        remapped = 0
        for i in range(16):
            sel = (i%4 if dx<0 else dx) + 4*(i//4 if dy<0 else dy)
            remapped |= ((indices >> (sel*bits)) & ((1<<bits)-1)) << (i*bits)
        out[start:start+length]=remapped.to_bytes(length,'little')
    return np.frombuffer(out,dtype=np.uint8)

def atlas(bank,origins):
    assert len(bank)==len(origins)
    out=np.zeros((SIZE//4,SIZE//4,16),dtype=np.uint8)
    used=np.zeros(out.shape[:2],dtype=bool)
    tiles=[]
    for i,(src,(x,y)) in enumerate(zip(bank,origins)):
        assert src.fmt==2 and all(v%4==0 for v in (x,y,src.width,src.height))
        assert x>=4 and y>=4 and x+src.width+4<=SIZE and y+src.height+4<=SIZE
        tiles.append((x,y,src.width,src.height))
        w,h=src.width//4,src.height//4
        x,y=x//4,y//4
        ref=used[y-1:y+h+1,x-1:x+w+1]
        assert not ref.any(), (i,'solapamiento')
        ref[:]=True
        dst=out[y:y+h,x:x+w]
        dst[:]=np.frombuffer(src.mips[0],np.uint8).reshape((h,w,16))
        for col in range(w):
            out[y-1,x+col]=remap(dst[0,col],-1,0)
            out[y+h,x+col]=remap(dst[-1,col],-1,3)
        for row in range(-1,h+1):
            out[y+row,x-1]=remap(out[y+row,x],0,-1)
            out[y+row,x+w]=remap(out[y+row,x+w-1],3,-1)
        assert dst.tobytes()==src.mips[0]
    return tiles,morton(out)

def opacity(action,tick):
    # La PAL calcula en float32 y trunca el canal al escribir en el vértice.
    # Ejemplos visibles: ROUND[90] = 50 y su cifra[96] = 169 (no 51 y 170).
    track=action.color
    assert (action.inherit & 32)==0
    if not track:return 255
    i=max(0,bisect_right(track.times,tick)-1)
    first=track.values[i]
    alpha=np.float32(first[3])
    if track.modes[i] and i+1<len(track.times) and tick>track.times[i]:
        t=np.float32((tick-track.times[i])/(track.times[i+1]-track.times[i]))
        slope=np.float32(first[6])
        weight=t*(slope+(np.float32(1)-slope)*t)
        alpha=alpha+weight*(np.float32(track.values[i+1][3])-alpha)
    return int(np.float32(255)*alpha)

def layers(ama,bank,root,tick):
    for q in ama.sample(root,tick):
        slot=q.slot
        src=bank[slot]
        if slot==11:
            assert root==0 and (src.width,src.height)==(688,368)
            assert q.uv==(0,0,172,184)
        else:
            assert q.uv==(0,0,src.width,src.height)
        (x,y),p1,(r,b),p3=q.xy
        assert p1==(r,y) and p3==(x,b) and x<=r and y<=b
        assert q.blend==1 and q.rgba[:3]==(1,1,1)
        assert not q.tint[3] or q.tint[0]==q.tint[1]==q.tint[2]
        alpha=opacity(ama.actions[q.action],tick)
        assert abs(alpha-round(255*q.rgba[3]))<=1
        if alpha and x<r and y<b:
            mul=round(255*(1-q.tint[3]))
            bias=round(255*q.tint[0]*q.tint[3])
            # 1/65536 de un píxel PAL. El ancho puede sobrepasar 4096 en
            # la entrada de las palabras, por eso los extremos son int.
            yield tuple(round(65536*v) for v in (x,y,r,b))+(slot,mul,bias,alpha)

def row(seq):
    return '{'+','.join(map(str,seq))+'}'

def bake(path,check):
    c=Cpk(path)
    header=ROOT/'vita/cutin_table.h'
    output=ROOT/'build/data/cutin.pal'
    if not check:
        output.parent.mkdir(exist_ok=True,parents=True)
        header.parent.mkdir(exist_ok=True,parents=True)
    records=[]; starts=[]; tables=[]
    with output.open('rb' if check else 'xb') as f:
        for i,lang in enumerate(LANG):
            a,nut=load_ui(c,'BUFNT_CUTIN',lang)
            tiles,raw=atlas(nut,ORIGIN[i])
            assert len(raw)==SIZE*SIZE
            if check:
                assert f.read(len(raw))==raw,lang
            else:
                f.write(raw)
            tables.append(row(map(row,tiles)))
            roots=[];slots=set()
            assert len(a.roots)==len(FREQUENCY)
            for cue,group in enumerate(a.roots):
                # Stop 82135930 comprueba los cuatro canales, no sólo el
                # número de frames de la acción. Los KO finales llegan al 180.
                channels=[ch for n in group for x in (a.actions[n.action],)
                          for ch in (x.position,x.texture,x.color,x.scale) if ch]
                assert not any(ch.loop for ch in channels)
                count=max(ch.frames for ch in channels)
                assert count==FREQUENCY[cue]
                offset=len(records)
                last=None
                for tick in range(count):
                    qs=tuple(layers(a,nut,cue,tick))
                    assert len(qs)<=2
                    if qs!=last:
                        slots.update(q[4] for q in qs)
                        out=qs+((0,)*8,)*(2-len(qs))
                        records.append(row([tick,len(qs),row(map(row,out))]))
                        last=qs
                roots.append(row([offset,len(records)]))
            assert slots==set(range(len(nut)))
            starts.append(row(roots))
            print(lang,len(slots),'BC3,',len(a.roots),'AMA,',sum(FREQUENCY),'muestras')
        if check:
            assert not f.read(1)
    assert len(records)<65536
    lines=['/* Generado por tools/pack_cutin.py sobre BUFNT_CUTIN. */',
           'typedef struct {unsigned short u,v,w,h;} BTCutinTile;',
           'typedef struct {int x0,y0,x1,y1; unsigned char slot,mul,bias,alpha;} BTCutinRect;',
           'typedef struct {unsigned short at,count; BTCutinRect q[2];} BTCutinKey;',
           'typedef struct {unsigned short first,end;} BTCutinRange;',
           'static const unsigned short cutinTicks[18]='+row(FREQUENCY)+';',
           'static const BTCutinTile cutinTiles[5][21]={',*map(lambda r:r+',',tables),'};',
           'static const BTCutinRange cutinRanges[5][18]={',*map(lambda r:r+',',starts),'};',
           'static const BTCutinKey cutinKeys[]={',*map(lambda r:r+',',records),'};','']
    data='\n'.join(lines)
    if check:assert header.read_text('ascii')==data
    else: header.write_bytes(data.encode('ascii'))
    print('CUTIN PAL OK:',len(records),'keys,',output.stat().st_size,'bytes')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('cpk',type=Path)

    ap.add_argument('--check',action='store_true')
    args=ap.parse_args()
    bake(args.cpk,args.check)
