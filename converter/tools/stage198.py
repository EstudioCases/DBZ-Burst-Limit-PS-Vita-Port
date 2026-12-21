"""Pack PAL UISTS_TOP and the two RPRO sizes, retaining the shared SEL1 tiles."""
from pathlib import Path
import math, struct, argparse, hashlib
import numpy as np
from cpk import Cpk
from ui import Ama,OutlinedFont,read_texts,load_ui
from ntxr import surfaces
from front import LANG
from portraits import morton
from pack_select import place

ROOT=Path(__file__).resolve().parents[1]
MB=1024**2
META=MB
REUSE=(0,1,5,6,7,10,11,12,15,16,17,20,22,23,26,30,31,38,39,46,50,51,59,60,61,62,65,66,68,71,72,73,75,76,77,78,79,80,81,82,83)
LANG_SLOTS=(2,8,13,18,24,36,40,42,44,48,49)

def atlas(group,rect,bank,w,h,bc1=False):
    sizes={i:(q.width,q.height) for i,q in group.items()}
    coords=place(sizes,w,h)
    dst=np.zeros((h//4,w//4,16),np.uint8)
    for i,q in group.items():
        x,y,a,b=coords[i]
        assert q.fmt==(0 if bc1 else 2) and not (x|y|a|b)&3
        buf=np.frombuffer(q.mips[0],np.uint8).reshape(b//4,a//4,-1)
        if bc1:buf=np.concatenate([buf,buf],axis=2)
        dst[y//4:(y+b)//4,x//4:(x+a)//4]=buf
        rect[i]=(x,y,a,b,bank)
    blocks=morton(dst)
    return np.frombuffer(blocks,np.uint8).reshape(-1,16)[:,:8].copy().tobytes() if bc1 else blocks

def texts(cp,lang,fonts):
    words=read_texts(cp.read(f'PAC/{lang}/FIX/LONG2_MENUCOMMON.BIN'))
    data=bytearray()
    for i,id in enumerate([5,1,6,4,3,39,14,12,13,16]):
        s=words[id].replace('’',"'").strip()
        n=0 if i<6 else 1
        g=fonts[n]
        row=[];left=0
        for c in s:
            if c==' ':left+=round(g.size*.35);continue
            z=g.glyphs[c]
            x,y=z.uv[:2]
            b=math.floor(z.bearing_x)
            row.append(struct.pack('<hHHH',left+b,x,y,86+n*2+g.slots[z.gid]))
            left+=math.floor(z.advance)+b
        assert 0<len(row)<=32 and 0<left<2048,(lang,s)
        data+=struct.pack('<HH',left,len(row))+b''.join(row).ljust(256,b'\0')
    return data

def timeline(a):
    # The long environmental tracks have independent subperiods (e.g. the
    # cloud at root 27). Intern exact geometry, reference it from the cycle.
    roots=[];frames=[];refs=[];quad={};cache={}
    for i in range(79):
        nodes=[a.actions[n.action]for n in a.roots[i] if n.action is not None]
        loops=[t.frames for v in nodes for t in (v.position,v.scale,v.color,v.texture) if t and t.frames>1 and t.loop]
        period=math.lcm(*loops) if loops else 0
        n=period or max(v.frames for v in nodes)
        if i==2:n=61+37;period=37
        if i==5:n=14
        if i==43:n=period=6
        if i==77:n=110;period=10
        roots.append(struct.pack('<IHH',len(frames),n,period))
        for tick in range(n):
            key=[]
            for q in a.sample(i,tick):
                if q.rgba[3]<=0:continue
                slot=q.slot
                if slot is None:
                    if q.rgba[1]<.3 and q.rgba[2]>.5:slot=91
                    elif i in (0,7) and q.z<2:slot=92
                    else:continue
                assert slot>=0
                uv=q.uv or (0,0,1,1)
                col=[round(255*f*(1-q.tint[3])) for f in q.rgba[:3]]
                plus=[round(255*f*q.tint[3]) for f in q.tint[:3]]
                if max(plus)>0 and min(plus)!=max(plus):
                    col=[min(255,u+v)for u,v in zip(col,plus)];plus=[0]*3
                if slot==92:col=[0]*3
                alpha=min(255,max(0,int(255*q.rgba[3]+1e-4)))
                xy=[round(f*16) for p in q.scaled() for f in p]
                if not all(-32768<=v<32768 for v in xy):
                    if min(xy[::2])>=960*16 or max(xy[::2])<=0:continue
                    raise ValueError((i,q))
                val=struct.pack('<8h4HhH8B',*xy,*map(round,uv),round(q.z),q.action,
                                slot,q.blend,alpha,plus[0],*col,0)
                key.append(quad.setdefault(val,len(quad)))
            k=tuple(key)
            if k not in cache:
                cache[k]=len(refs);refs.extend(k)
            frames.append(struct.pack('<IHH',cache[k],len(k),0))
    assert len(quad)<65536
    print('AMA roots',len(roots),'frames',len(frames),'refs',len(refs),'poses',len(quad))
    if len(refs)%2:refs.append(0)
    return (len(frames),len(refs),len(quad),
            b''.join(roots+frames)+np.array(refs,dtype='<u2').tobytes()+b''.join(quad))

def build(cp,out):
    fonts=OutlinedFont(cp,64),OutlinedFont(cp,40)
    assert [len(g.bank) for g in fonts]==[2,2]
    arrow=load_ui(cp,'UICMN_WINDOW','SP')[1][8]
    rect=[(0,0,0,0,0)]*92
    cache={}
    for lm,lang in enumerate(LANG):
        base=f'PAC/{lang}/FIX/'
        t=list(surfaces(cp.read(base+'UISTS_TOP.NUT')))
        ama=cp.read(base+'_UISTS_TOP.AMA')
        if not lm:
            start=t
            fixed={i:t[i]for i in range(86)if i not in LANG_SLOTS+REUSE}
            fixed[90]=arrow
            for i in REUSE:rect[i]=(0,0,t[i].width,t[i].height,3 if t[i].fmt==0 else 4)
            out.write(atlas({i:z for i,z in fixed.items() if z.fmt==0},rect,0,2048,2048,True))
            out.write(atlas({i:z for i,z in fixed.items() if z.fmt==2},rect,1,2048,2048))
        assert all(t[i].mips[0]==start[i].mips[0]for i in range(86)if i not in LANG_SLOTS)
        loc={i:t[i]for i in LANG_SLOTS}
        loc.update({86+i:q for i,q in enumerate(fonts[0].bank+fonts[1].bank)})
        local=atlas(loc,rect,2,2048,1024)
        if ama not in cache:cache[ama]=timeline(Ama(ama))
        frames,refs,quads,data=cache[ama]
        meta=struct.pack('<4s5I',b'ST81',lm,frames,refs,quads,len(data))
        meta+=b''.join(struct.pack('<5H',*r)for r in rect)
        meta+=texts(cp,lang,fonts)+data
        print(lang,'bytes',len(meta),flush=True)
        assert len(meta)<=META
        out.write(meta.ljust(META,b'\0'))
        out.write(local)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('cpk',type=Path)

    parser.add_argument('--out',type=Path,default=ROOT/'build/data/stage198.pal')
    parser.add_argument('--check',action='store_true')
    a=parser.parse_args()
    import io
    bank=io.BytesIO()
    build(Cpk(a.cpk),bank)
    b=bank.getvalue()
    assert len(b)==21*MB
    if a.check:
        with a.out.open('rb') as f:
            assert f.read(len(b))==b
            v=f.read(16)
            if v:assert struct.unpack('<4s3I',v)==(b'STV1',a.out.stat().st_size,528,232)
    else:
        with a.out.open('xb') as f:f.write(b)
    print('stage198 OK',len(b),hashlib.sha256(b).hexdigest())
if __name__=='__main__':main()
