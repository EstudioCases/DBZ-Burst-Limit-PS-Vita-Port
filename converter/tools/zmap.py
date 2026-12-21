"""Bake the three Z Chronicles maps and all 54 playable entries from PAL."""
from pathlib import Path
import struct
import argparse
import numpy as np
from PIL import Image,ImageEnhance
from ui import Cpk,load_ui,OutlinedFont
from portraits import morton
from ntxr import surfaces

ROOT=Path(__file__).resolve().parents[1]
LANG=('SP','UK','DU','FR','IT')
ARCS=((50,9,6),(28,20,17),(0,25,39))
def title(text,font,pages):
    im=Image.new('RGBA',(2048,40))
    pen=4
    for ch in text:
        if ch in ' \n':pen+=11;continue
        g=font.glyphs[ch]
        im.alpha_composite(pages[g.gid].crop(g.uv),(round(pen+g.bearing_x),0))
        pen+=g.bearing_x+g.advance-1
    im=im.crop(im.getbbox())
    return im.resize((min(932,round(im.width*26/im.height)),26),Image.Resampling.LANCZOS)
def build(path):
    cpk=Cpk(path)
    font=OutlinedFont(cpk,40)
    pages={s.gid:s.pixels() for s in font.bank}
    layout,art=load_ui(cpk,'UIZCR_TOP','SP')
    bank=list(surfaces(cpk.read('PAC/CMN/FIX/UIZCR_ALL.NUT')))
    blocks=np.zeros((512,1024,16),np.uint8)
    points=[]
    for arc,(base,count,first) in enumerate(ARCS):
        qs=layout.sample(13+arc,120)
        for j in range(count):
            (l,t),_,(r,b),_=qs[j].xy
            idx=len(points)
            points.append((round((l+r)*.5),round((t+b)*.5)))
            f=bank[base+j]
            assert (f.width,f.height,f.fmt)==(420,236,2)
            x,y=1+107*(idx%9),1+61*(idx//9)
            blocks[y:y+59,x:x+105]=np.frombuffer(f.mips[0],np.uint8,count=420*236).reshape(59,105,16)
    # Copy the four quadrants of the original DXT1 background into the
    # free area of the DXT5 sheet. Only opaque colour blocks are used.
    bg=art[11]
    assert (bg.width,bg.height,bg.fmt)==(1280,720,0)
    src=np.frombuffer(bg.mips[0],np.uint8,count=1280*720//2).reshape(180,320,8)
    for k in range(4):
        tile=blocks[368:458,162*k:162*k+160]
        tile[:,:,:2]=255
        tile[:,:,8:]=src[k//2*90:k//2*90+90,k%2*160:k%2*160+160]
    for slot,x,y,w,h in [(2,652,368,440,256),(10,770,368,80,44),(3,792,368,32,32)]:
        s=art[slot]
        assert s.width==w and s.height==h and s.fmt==2
        blocks[y:y+h//4,x:x+w//4]=np.frombuffer(s.mips[0],np.uint8,count=w*h).reshape(h//4,w//4,16)
    dst=ROOT/'build/data/zmap.ubc'
    dst.parent.mkdir(parents=True,exist_ok=True)
    with dst.open('wb') as out:
        out.write(struct.pack('<54h54h',*[p[0] for p in points],*[p[1] for p in points]))
        out.write(morton(blocks))
        for lang in LANG:
            data=cpk.read(f'PAC/{lang}/FIX/ZCT.NFX')
            at=struct.unpack_from('>I',data,12)[0]
            offsets=struct.unpack_from('>65I',data,at+4)
            names=[data[at+offsets[i]:at+offsets[i+1]-4].decode('utf-16-be')
                   for _,n,f in ARCS for i in range(f,f+n)]
            im=Image.new('RGBA',(1024,1024))
            pos=[]
            x=y=2
            tiles=[title(s,font,pages) for s in names]
            shelves=[]
            pos=[None]*54
            for i,t in sorted(enumerate(tiles),key=lambda p:-p[1].width):
                row=next((j for j,x in enumerate(shelves) if x+t.width+2<=1024),len(shelves))
                if row==len(shelves):shelves.append(2)
                x,y=shelves[row],row*28+1
                shelves[row]+=t.width+3
                im.paste(t,(x,y));pos[i]=(x,y,t.width,26)
            assert len(shelves)*28<=720,(lang,len(shelves))
            _,labels=load_ui(cpk,'UIZCR_TOP',lang)
            for k in range(3):
                tag=labels[5+k].pixels()
                im.paste(tag.resize((1000,79),Image.Resampling.LANCZOS),(8,733+94*k))
            print(lang,len(shelves),ascii(names[0]),ascii(names[-1]))
            out.write(b''.join(struct.pack('<4H',*p) for p in pos))
            out.write(im.tobytes())
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    build(parser.parse_args().archive)
