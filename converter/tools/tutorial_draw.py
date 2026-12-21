"""Convert the supplied PAL training cards to swizzled BC3. No hardcoded locale."""
from pathlib import Path
import argparse
import hashlib
import numpy as np
from PIL import Image
from ui import Cpk, OutlinedFont, load_ui
from ntxr import surfaces
from portraits import morton
from zchron import add_aligned

ROOT=Path(__file__).resolve().parents[1]
GROUPS=[('BEGI',19),('INTE',5),('UPPE1',15),('UPPE2',8)]
PAGE=1024*512

def convert(cp):
    # 47 exercise illustrations. The PAL artwork index restarts after each group.
    for name,count in GROUPS:
        part=list(surfaces(cp.read('PAC/CMN/FIX/BUTUT_'+name+'.NUT')))
        assert len(part)==count
        for tex in part:
            assert (tex.width,tex.height,tex.fmt)==(1280,720,0)
            img=tex.pixels().resize((768,432),Image.Resampling.LANCZOS)
            assert img.getchannel('A').getextrema()==(255,255)
            page=np.zeros((128,256,16),np.uint8)
            add_aligned(page,img,0,0)
            yield morton(page)
    # #AMA trees 0..15: all balloons are used except NUT slot 7.
    # Slot 6 is the small RLE resident in tutorial_card.h. Preserve all DXT5 bits.
    a,b=load_ui(cp,'BUTUT_MODE')
    for i in range(16):
        q,p=a.sample(i,0)
        assert q.slot==(6,2,6,3,0,4,1,5)[i//2] and p.slot is None
        assert q.action==1+i and p.action==20+i
        for t in range(25):
            k=t%15 if i&2 else t
            s=1.+(.004*min(k,5) if i&2 else .001*min(k,10))
            r=a.sample(i,t)[0]
            assert abs((r.xy[2][0]-r.xy[0][0])/b[q.slot].width-s)<1.e-5
    for tex in b[:6]:
        assert tex.fmt==2
        w,h=tex.width//4,tex.height//4
        page=np.zeros((128,256,16),np.uint8)
        page[:h,:w]=np.frombuffer(tex.mips[0],'u1',w*h*16).reshape(h,w,16)
        yield morton(page)
    # The normal FUCHI outline would become opaque with a black vertex tint.
    # Carry the glyph coverage separately for black text only. Same 40px cells
    # and advances as zchron.py. The regular outlined font remains in zArt.
    page=np.zeros((64,512,16),np.uint8)
    for tex,y in zip(OutlinedFont(cp,40).bank,(0,120),strict=True):
        font=tex.pixels()
        a=np.asarray(font,dtype=np.uint16)
        alpha=((a[:,:,0]*a[:,:,3]+127)//255).astype(np.uint8)
        tile=Image.new('RGBA',font.size,(255,255,255,255))
        tile.putalpha(Image.fromarray(alpha))
        add_aligned(page,tile,0,y)
    yield morton(page)

def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('cpk',type=Path)
    arg.add_argument('dest',type=Path,nargs='?',default=ROOT/'build/data/tutorial.ubc')
    arg.add_argument('--check',action='store_true')
    ns=arg.parse_args()
    digest=hashlib.sha256()
    with ns.dest.open('rb' if ns.check else 'wb') as bank:
        for i,page in enumerate(convert(Cpk(ns.cpk))):
            assert len(page)==PAGE
            if ns.check:
                if bank.read(PAGE)!=page:raise SystemExit('Mismatch at page '+str(i))
            else:bank.write(page)
            digest.update(page)
        if i!=53 or bank.tell()!=54*PAGE or ns.check and bank.read(1):
            raise SystemExit('Invalid bank size')
    print('PAL tutorial cards OK:',i+1,'pages,',54*PAGE,'bytes SHA-256',digest.hexdigest())
if __name__=='__main__':main()
