"""Read the PAL localization banks and original roster selection icons."""
from pathlib import Path
from PIL import Image
from cpk import Cpk
from front import native_font,LANG
from pack_select import place,meta
ROOT=Path(__file__).resolve().parents[1]
from ui import read_texts
from ntxr import surfaces

def pack(cpk,dest):
    font=native_font(cpk)
    icon=list(surfaces(cpk.read('PAC/SP/FIX/UICMN_WINDOW.NUT')))
    ki=list(surfaces(cpk.read('PAC/CMN/FIX/UICHS_DRAM.NUT')))[1]
    with dest.open('wb') as out:
        for lang in LANG:
            def table(name):
                return read_texts(cpk.read(f'PAC/{lang}/FIX/LONG2_{name}.BIN'))
            vs,dr,pr=map(table,('VS_COM','DRAMAPIECE','PROPERNOUN'))
            items=[font(vs[i],430) for i in (21,17,26,27)]
            items.extend(font(dr[i],320) for i in (14,17,18))
            items.extend(icon[i].pixels() for i in (14,11,12))
            items.append(ki.pixels())
            items.extend(font(pr[i],370) for i in range(84,126))
            items.extend(font(vs[i].replace('\uff1f','?')) for i in (24,20))
            coords=place({i:(q.width+2,q.height+2) for i,q in enumerate(items)},1024,1024)
            buf=Image.new('RGBA',(1024,1024))
            for i,q in enumerate(items):
                x,y,w,h=coords[i]
                buf.paste(q,(x,y));coords[i]=(x,y,w-2,h-2)
            out.write(meta(coords,56));out.write(buf.tobytes())
            print(lang,len(items),out.tell())

if __name__=='__main__':
    dest=ROOT/'build/data'
    dest.mkdir(parents=True,exist_ok=True)
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    args=parser.parse_args()
    cpk=Cpk(args.archive)
    pack(cpk,dest/'loadout.bin')
