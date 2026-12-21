"""Convert UICHS/UISTS PAL sprites and their AMA actions to native Vita atlases."""
import argparse
from pathlib import Path
import struct
import numpy as np
from PIL import Image
from cpk import Cpk
from ntxr import surfaces
from ui import Ama,read_texts
from front import _face,native_font,LANG
from portraits import morton
ROOT=Path(__file__).resolve().parents[1]
# Native actor order to LONG2 proper nouns and AMA actions (Trunks inserted after Krillin).
NAMES=(0,3,5,20,16,4,14,15,18,19,17,13,2,1,11,9,8,12,10,6,7)
ACTIONS=(0,3,6,5,16,4,14,15,20,19,17,13,2,1,11,10,9,12,18,7,8)
CHAR=(2,8,17,13,50,10,42,45,61,59,55,40,6,4,32,30,26,36,57,19,22)
def place(sizes,w,h):
    placed={}
    for i,(dx,dy) in sorted(sizes.items(),key=lambda z:(-z[1][1],-z[1][0])):
        fits=[]
        for x in {0}|{l+a for l,t,a,b in placed.values()}:
            if x+dx>w:continue
            y=max((t+b for l,t,a,b in placed.values() if l<x+dx and l+a>x),default=0)
            if y+dy<=h:fits.append((y,x))
        if not fits:raise ValueError((i,dx,dy,max(t+b for l,t,a,b in placed.values()),w,h))
        y,x=min(fits)
        placed[i]=(x,y,dx,dy)
    return placed

def meta(table,n):
    return b"".join(struct.pack("<4H",*table.get(i,(0,0,0,0))) for i in range(n))

def pack(cpk,dest):
    def load(stem,lang="SP"):
        return list(surfaces(cpk.read(f"PAC/{lang}/FIX/{stem}_TOP.NUT")))
    def actions(stem):
        return Ama(cpk.read(f"PAC/SP/FIX/_{stem}_TOP.AMA"))
    c,s=load("UICHS"),load("UISTS")
    ac,ast=actions("UICHS"),actions("UISTS")
    # Keep the original UBC1 backgrounds and UBC3 artwork as whole 4x4 blocks.
    back={66:c[66],**{100+i:s[i] for i in [1,7,12,17,23,39]}}
    main={i:c[i] for i in CHAR+(23,28,33,37,53,62,68,69,72)}
    main.update({100+i:s[i] for i in [0,5,6,10,11,15,16,20,22,26,30,46]})
    extra=[]
    def parts(code,quads,base,bank):
        for q in quads:
            if q.slot is None or q.rgba[3]<.01:continue
            tex=base+q.slot
            main[tex]=bank[q.slot]
            a,b=q.scaled()[0],q.scaled()[2]
            extra.append(struct.pack("<11h",code,tex,*map(round,q.uv),*map(round,a),*map(round,b),round(255*q.rgba[3])))
    for side in range(2):
        for i,j in enumerate(ACTIONS):
            if i in (9,18,4,3):continue
            parts(i+side*21,ac.sample(24+2*j+side,80)[1:],0,c)
    for i,r in enumerate([9,16,23,30,37,44]):
        parts(42+i,[q for q in ast.sample(r,80) if q.slot not in (4,63,67,74,84)],100,s)
    print("cells",len(main),sum(t.width*t.height for t in main.values()),"parts",len(extra))
    regions={}
    buffers=[]
    for group,bpp in ((back,8),(main,16)):
        coords=place({i:(q.width,q.height) for i,q in group.items()},4096,2048)
        regions.update(coords)
        dst=np.zeros((512,1024,bpp),np.uint8)
        for i,(x,y,w,h) in coords.items():
            raw=group[i]
            assert raw.fmt==(0 if bpp==8 else 2) and (x|y|w|h)%4==0
            dst[y//4:(y+h)//4,x//4:(x+w)//4]=np.frombuffer(raw.mips[0],np.uint8).reshape(h//4,w//4,bpp)
        if bpp==8:
            # Same Morton order as portraits.py with 8-byte UBC1 blocks.
            dst=np.concatenate([dst,dst],axis=2)
            buffers.append(np.frombuffer(morton(dst),np.uint8).reshape(-1,16)[:,:8].copy().tobytes())
        else:buffers.append(morton(dst))
    letter=native_font(cpk)
    with dest.open("wb") as out:
        out.write(struct.pack("<4sI",b"SEL1",len(extra)))
        out.write(meta(regions,192));out.write(b"".join(extra))
        for buf in buffers:out.write(buf)
        for lang in LANG:
            ch,st=(c,s) if lang=="SP" else (load("UICHS",lang),load("UISTS",lang))
            def words(key):
                return read_texts(cpk.read(f"PAC/{lang}/FIX/LONG2_{key}.BIN"))
            noun,cmd=words("PROPERNOUN"),words("MENUCOMMON")
            items={i:letter(noun[n],258) for i,n in enumerate(NAMES)}
            for i,text in enumerate([cmd[8],cmd[9],"CPU",cmd[12],cmd[13],cmd[14],["Forma","Form","Form","Forme","Forma"][LANG.index(lang)],cmd[5],cmd[3],cmd[6],cmd[4],cmd[1],cmd[7]]):
                items[21+i]=letter(text,360)
            for i,k in enumerate(("cross","circle","triangle","square")):items[34+i]=_face(k)
            for i,src in enumerate([ch[67],st[44],ch[64],ch[65],st[42]]):
                im=src.pixels()
                im.thumbnail(((255,120),(233,155),(320,76),(320,76),(357,156))[i],Image.Resampling.LANCZOS)
                items[38+i]=im
            tiles=place({i:(im.width+2,im.height+2) for i,im in items.items()},1024,1024)
            buf=Image.new("RGBA",(1024,1024))
            for i,im in items.items():
                x,y,w,h=tiles[i];tiles[i]=(x,y,w-2,h-2)
                buf.paste(im,(x,y))
            out.write(meta(tiles,48));out.write(buf.tobytes())
            print(lang,flush=True)
if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("archive",type=Path)
    opt=args.parse_args()
    out=ROOT/"build/data"
    out.mkdir(exist_ok=True,parents=True)
    pack(Cpk(opt.archive),out/"select.ubc")
