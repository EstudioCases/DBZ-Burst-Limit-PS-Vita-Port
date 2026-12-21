"""Convert PAL UIMIN, RPRO type and LONG2 texts to native GXM assets."""
from pathlib import Path
import struct
import argparse
from PIL import Image,ImageChops,ImageDraw
from ui import Cpk,load_ui,OutlinedFont,read_texts
ROOT=Path(__file__).resolve().parents[1]
LANG=['SP','UK','DU','FR','IT']
ORDER=(0,1,3,4,2,5)
screen=(960,544)
def layer(dst,bank,quads,skip=()):
    for q in quads:
        if q.rgba[3]<=0 or q.slot in skip: continue
        x,y=map(round,q.scaled()[0]);r,b=map(round,q.scaled()[2])
        if r<=0 or b<=0 or x>=960 or y>=544 or x>=r or y>=b: continue
        color=tuple(min(255,max(0,round(c*255))) for c in q.rgba)
        if q.slot is None:
            tile=Image.new('RGBA',(r-x,b-y),color)
        elif q.slot>=0:
            tile=bank[q.slot].pixels().crop(tuple(round(c) for c in q.uv))
            tile=tile.resize((r-x,b-y),Image.Resampling.BILINEAR)
            if color!=(255,255,255,255):
                tile=ImageChops.multiply(tile,Image.new('RGBA',tile.size,color))
            if q.tint[3]:
                tint=Image.new('RGBA',tile.size,tuple(round(c*255) for c in q.tint[:3])+(255,))
                tint.putalpha(tile.getchannel('A'))
                tile=Image.blend(tile,tint,q.tint[3])
        else:continue
        if q.blend==2:
            l,u=max(0,x),max(0,y);right,bot=min(960,r),min(544,b)
            tile=tile.crop((l-x,u-y,right-x,bot-y))
            tile=ImageChops.multiply(tile,Image.merge('RGBA',[tile.getchannel('A')]*4))
            dst.paste(ImageChops.add(dst.crop((l,u,right,bot)),tile),(l,u))
        else:dst.alpha_composite(tile,(x,y))

def backdrops(cpk,out,preview):
    top,bank=load_ui(cpk,'UIMIN_TOP')
    char,cbank=load_ui(cpk,'UIMIN_CR1')
    with (out/'main.pal').open('wb') as f:
        for sub in (0,1):
            for page,i in enumerate(ORDER):
                dst=Image.new('RGBA',screen,'black')
                # The online captions are not part of this local build.
                omit=(12,30)
                if sub:
                    layer(dst,bank,top.sample(65+i,60),omit)
                    if i==0:layer(dst,cbank,char.sample(4,60))
                else:
                    base=9+5*i
                    layer(dst,bank,top.sample(base,55),omit)
                    layer(dst,bank,top.sample(12+5*ORDER[(page+1)%6],55),omit)
                    layer(dst,bank,top.sample(58,55))
                    if i==0:layer(dst,cbank,char.sample(1,40))
                if preview:dst.save(ROOT/f'main{sub}{page}.png')
                f.write(dst.tobytes())
    print('PAL', (out/'main.pal').stat().st_size,flush=True)

def _face(symbol):
    """Draw the four physical Vita marks with a light rim at a 32 px target."""
    scale = 8
    out = Image.new("RGBA", (32 * scale, 32 * scale))
    draw = ImageDraw.Draw(out)

    def points(*coords):
        return tuple(round(p * scale - .5) for p in coords)

    draw.ellipse(points(.2, .2, 31.8, 31.8), fill="#07090d")
    draw.ellipse(points(1.7, 1.7, 30.3, 30.3), fill="#acb6c1")
    draw.ellipse(points(2.8, 2.8, 29.2, 29.2), fill="#141820")
    draw.chord(points(3.2, 3.2, 28.8, 27.5), 185, 355, fill="#29313d")
    width = 3 * scale
    if symbol == "cross":
        draw.line(points(8.7, 8.7, 23.3, 23.3), "white", width)
        draw.line(points(8.7, 23.3, 23.3, 8.7), "white", width)
    elif symbol == "circle":
        draw.ellipse(points(6.7, 6.7, 25.3, 25.3), outline="white", width=width)
    elif symbol == "square":
        draw.rectangle(points(7.7, 7.7, 24.3, 24.3), outline="white", width=width)
    elif symbol == "triangle":
        draw.polygon(points(16, 5.2, 26.8, 23.6, 5.2, 23.6), fill="white")
        draw.polygon(points(16, 10.6, 22.1, 21, 9.9, 21), fill="#181e27")
    else:
        raise ValueError(symbol)
    return out.resize((32, 32), Image.Resampling.LANCZOS)


def native_font(cpk):
    font=OutlinedFont(cpk,40)
    pages=[q.pixels() for q in font.bank]
    def render(text,limit=800):
        pen=12
        run=[]
        for c in text.replace('\n',' ').replace('\u3000',' ').replace('’',"'").replace('œ','oe').replace('…','...'):
            if c==' ':pen+=10;continue
            if c not in font.glyphs:raise ValueError((text,c))
            g=font.glyphs[c]
            run.append((pages[font.slots[g.gid]].crop(g.uv),round(pen+g.bearing_x)))
            pen+=g.bearing_x+g.advance-2
        row=Image.new('RGBA',(round(pen)+36,40))
        for cell,x in run:row.alpha_composite(cell,(x,0))
        left,_,right,_=row.getbbox()
        row=row.crop((left,0,right,40))
        return row.resize((min(limit,round(row.width*.865)),35),Image.Resampling.LANCZOS)
    return render

def build_atlas(cpk,out,lang,letter,preview):
    top,bank=load_ui(cpk,'UIMIN_TOP',lang)
    idx=LANG.index(lang)
    atlas=Image.new('RGBA',(2048,2048))
    x=y=h=0
    cells=[]
    def add(im,dx=0,dy=0):
        nonlocal x,y,h
        w,r=im.size
        if x+w+2>atlas.width:x=0;y+=h+4;h=0
        assert y+r<=atlas.height,(lang,x,y,r)
        atlas.paste(im,(x,y))
        cells.append((x,y,w,r,dx,dy));x+=w+4;h=max(h,r)
    for root in [71]+[74+i for i in ORDER]:
        layerim=Image.new('RGBA',screen)
        layer(layerim,bank,top.sample(root,55))
        rect=layerim.getbbox()
        add(layerim.crop(rect),*rect[:2])
    def txt(name):
        return read_texts(cpk.read(f'PAC/{lang}/FIX/LONG2_{name}.BIN'))
    main,vs,trial,tuto,opts,story,com=[txt(k) for k in ('MAINMENU','VS_COM','TRIAL_SURVIVAL','TUTORIAL','OPTION','ZCHRONICLE','MENUCOMMON')]
    adhoc=['Batalla Ad Hoc','Ad Hoc Battle','Ad-hoc-Kampf','Combat ad hoc','Battaglia ad hoc'][idx]
    offline=['Ad Hoc no disponible','Ad Hoc unavailable','Ad-hoc nicht verfügbar','Ad hoc indisponible','Ad hoc non disponibile'][idx]
    second=['Conecta un segundo mando','Connect a second controller','Zweiten Controller verbinden','Connecter une seconde manette','Collega un secondo controller'][idx]
    later=['Aún no disponible','Not yet available','Noch nicht verfügbar','Pas encore disponible','Non ancora disponibile'][idx]
    rows=list(main[1:7])+list(story[1:3])+[vs[1],vs[2],vs[280],adhoc]+list(trial[1:4])+list(tuto[1:4])+list(opts[1:6])+[opts[86],opts[88],com[12],com[13],com[14],offline,second,later]
    assert len(rows)==31
    for i,s in enumerate(rows):
        add(letter(s,259 if i<6 else 355 if i<25 else 485))
    for k in (7,8,9,10,12,11):
        value=main[k]
        if k==8:value=vs[5]
        if k==9:value=trial[5]
        for s in (value.splitlines()+[' '])[:2]:
            add(letter(s,794) if s.strip() else Image.new('RGBA',(1,1)))
    add(_face('cross'))
    add(_face('circle'))
    arrow=load_ui(cpk,'UICMN_WINDOW',lang)[1][8].pixels()
    arrow=ImageChops.multiply(arrow,Image.new('RGBA',(32,32),(255,241,0,255)))
    add(arrow)
    add(arrow.transpose(Image.Transpose.FLIP_TOP_BOTTOM))
    for value in (story[3],story[4],vs[5],vs[6],vs[284],trial[5],trial[6],trial[7],tuto[7],tuto[5],tuto[6],trial[14],trial[15],trial[16]):
        lines=[]
        for word in value.split():
            if lines and (len(lines)==2 or letter(lines[-1]+' '+word).width<660):lines[-1]+=' '+word
            else:lines.append(word)
        for line in (lines+['',''])[:2]:add(letter(line,833) if line else Image.new('RGBA',(1,1)))
    for value in (trial[10],trial[11],trial[12],trial[20],trial[21],trial[2]):add(letter(' '.join(value.split()),435))
    height=(y+h+7)&~7
    if preview:atlas.crop((0,0,2048,height)).save(ROOT/f'page{idx}.png')
    with (out/f'pal{idx}.bin').open('wb') as f:
        f.write(struct.pack('<4sIII',b'MNU1',2048,height,len(cells)))
        for row in cells:f.write(struct.pack('<6H',*row))
        f.write(atlas.crop((0,0,2048,height)).tobytes())
    print(lang,height,len(cells),flush=True)

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('cpk',type=Path)
    args.add_argument('--preview',action='store_true')
    args.add_argument('--atlas-only',action='store_true')
    args=args.parse_args()
    cpk=Cpk(args.cpk)
    out=ROOT/'build/data'
    if not args.atlas_only:backdrops(cpk,out,args.preview)
    letter=native_font(cpk)
    for lang in LANG:build_atlas(cpk,out,lang,letter,args.preview)
