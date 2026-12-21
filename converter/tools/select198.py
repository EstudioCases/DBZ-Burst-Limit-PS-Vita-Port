"""Convert PAL UICHS AMA and NUT data to GXM blocks and ARM curves."""
from pathlib import Path
import math
import numpy as np
from ui import Cpk,load_ui,OutlinedFont,read_texts
from portraits import morton
from pack_select import ACTIONS,NAMES,CHAR,place
from front import LANG

def build(path,header,bank):
    cp=Cpk(path)
    font=OutlinedFont(cp,64)
    def charset(g):
        code={ch:ord(ch) for ch in g if ord(ch)<127}
        code.update({ch:i+128 for i,ch in enumerate(sorted(set(g)-set(code)))})
        code[' ']=32
        assert max(code.values())<256
        return code
    codes=charset(font.glyphs)
    small=charset(OutlinedFont(cp,40).glyphs)
    def string(s,table=codes):
        s=s.strip().replace('　',' ').replace('’',"'").replace('œ','oe').replace('？','?')
        return '"'+''.join(chr(x) if 32<=x<=126 and x not in (34,92) else '\\%03o'%x for x in (table[c] for c in s))+'"'
    out=['/* Generated from UICHS_TOP and RPRO. See tools/select198.py. */']
    def init(a):
        if isinstance(a,(list,tuple)):return '{'+','.join(map(init,a))+'}'
        if isinstance(a,float):return f'{a:.5f}f'
        return str(a)
    def emit(kind,name,a):
        out.extend(['static const '+kind+' '+name+'={',',\n'.join(map(init,a)),'};'])
    def box(q):
        (x,y),(r,b)=q.xy[0],q.xy[2]
        return tuple(map(float,[x,y,r-x,b-y]))
    def quad(q):
        return [box(q),q.slot,*map(round,q.uv)]
    metrics=[[0]*5 for _ in range(256)]
    for c,g in font.glyphs.items():
        x,y=g.uv[:2]
        dx=math.floor(g.bearing_x)
        metrics[codes[c]]=[x,y,80+font.slots[g.gid],dx,math.floor(g.advance)+dx]
    metrics[32]=[0,0,80,0,22]
    emit('SrGlyph','srMetrics[256]',metrics)
    coords=[];words=[];titles=[];hints=[];locales=[]
    arrow=load_ui(cp,'UICMN_WINDOW','SP')[1][8]
    with bank.open('wb') as outbin:
        for lang in LANG:
            ac,nt=load_ui(cp,'UICHS_TOP',lang)
            def read(name):return read_texts(cp.read(f'PAC/{lang}/FIX/LONG2_{name}.BIN'))
            names,com,trial=map(read,['PROPERNOUN','MENUCOMMON','TRIAL_SURVIVAL'])
            words.append(list(map(string,[*(names[n] for n in NAMES),com[8],com[9],trial[30],trial[31],trial[28]])))
            hints.append([string(com[i],small) for i in [14,12,15,13]])
            titles.append([quad(q) for q in ac.sample(5,70) if q.slot==67 and q.rgba[3]>.005])
            group={i:nt[i] for i in [0,9,14,15,49,51,52,70,71,75,64,65,67,73,74]}
            group[79]=arrow;locales.append(ac)
            pos=place({i:(q.width,q.height) for i,q in group.items()},2048,1728)
            for i,raw in enumerate(font.bank):
                pos[80+i]=(0,1728+192*i,raw.width,raw.height)
                group[80+i]=raw
            coords.append([pos.get(i,(0,0,0,0)) for i in range(82)])
            dst=np.zeros((512,512,16),np.uint8)
            for i,(x,y,w,h) in pos.items():
                raw=group[i]
                assert raw.fmt==2 and (x|y|w|h)%4==0
                dst[y//4:(y+h)//4,x//4:(x+w)//4]=np.frombuffer(raw.mips[0],np.uint8).reshape(h//4,w//4,16)
            outbin.write(morton(dst))
            print(lang,words[-1][:2],words[-1][-5:],flush=True)
    emit('SelectRect','srRect[5][82]',coords)
    emit('char *const','srWords[5][26]',words)
    emit('char *const','srHint[5][4]',hints)
    emit('SrPart','srTitles[5][2]',titles)
    grid=[];layers=[];glows=[]
    for s in range(2):
        cards=[q for q in ac.sample(2+s,80) if q.rgba[3]>.005]+list(ac.sample(6+s,0)[:3])
        rows=[sorted((box(q) for q in cards if q.slot==i),key=lambda p:p[1]) for i in [68,2,69]]
        assert all(len(row)==10 for row in rows)
        grid.append(list(zip(*rows)))
        layers.append([[quad(q) for q in ac.sample(24+2*k+s,80) if q.rgba[3]>.005] for k in ACTIONS])
        glows.append(quad(ac.sample(6+s,5)[3]))
    emit('SrBox','srGrid[2][10][3]',grid)
    emit('SrPart','srFaces[2][21][3]',layers)
    emit('SrPart','srGlow[2]',glows)
    emit('unsigned char','srRibbons[21]',list(CHAR))
    emit('SrPart','srSky[8]',[quad(q) for q in ac.sample(4,0)])
    emit('SrPart','srShade[2]',[quad(q) for q in ac.sample(5,70)[:2]])
    for i in [108,110,111,112,113,114,123]:
        z=ac.actions[i];vals=[]
        for f in range(z.frames):
            r,g,b,a=z.color.sample(f)[:4]
            vals.append(str(round(a*255)) if i!=108 else '0x%02x%02x%02x'%(round(r*255),round(g*255),round(b*255)))
        out.append('static const '+('unsigned' if i==108 else 'unsigned char')+' srA%d[]={'%i+','.join(vals)+'};')
    # Position and UV samples for the four entry roots. Keep the fighter
    # ID and the selected column dynamic, including the two ghost tracks.
    anim=[];dates=[0];head=[];spans=[]
    for ac in locales:
        start=[len(head)]
        for t in range(82):
            parts=ac.sample(0,t)
            for i in [8,11,12,13,14,15]:
                q=parts[i]
                if q.rgba[3]<.002:continue
                head.append([*map(lambda n:round(n*8),box(q)),q.slot,round(255*q.rgba[3]),int(i in (8,12))])
            start.append(len(head))
        spans.append(start)
    emit('SrHeading','srHead[]',head)
    emit('unsigned short','srHeadStart[5][83]',spans)
    for t in range(82):
        batch=[]
        for root in range(4):
            side=root%2
            end=ac.sample(root,80)
            for j,q in enumerate(ac.sample(root,t)):
                if q.rgba[3]<.002 or (not root and j in [8,11,12,13,14,15]):continue
                row=0;slot=q.slot
                if root>=2 and slot==2:
                    # Each card has one underlying copy for the motion trail.
                    x=end[j].xy[0][1]
                    row=min(range(10),key=lambda k:abs(grid[side][k][1][1]-x))-4-side
                if slot is None:
                    if not root and j==16:slot=90
                    else:slot=92 if j==(6 if side else 10) else 91
                if slot==1:continue # provided by sr_column together with its portrait
                u,v,r,b=q.uv or (0,0,0,0)
                data=[*map(lambda n:round(n*8),box(q)),*map(round,(u,v,r,b)),slot,side,row,round(255*q.rgba[3])]
                batch.append((q.z,data))
        anim.extend(a for _,a in sorted(batch,key=lambda p:-p[0]))
        dates.append(len(anim))
    emit('SrEntry','srIntro[]',anim)
    emit('unsigned short','srIntroStart[83]',dates)
    header.write_text('\n'.join(out)+'\n','ascii')
if __name__=='__main__':
    import sys
    root=Path(__file__).resolve().parents[1]
    build(sys.argv[1],root/'vita/select198.h',root/'build/data/select198.pal')
