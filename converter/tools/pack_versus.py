"""Generate compact Vita-native PAL Versus speech, sound and captions."""
from catalogue import lookup
from pathlib import Path
import argparse, csv, struct, os, re, collections
from cpk import Cpk
from dialogue import calls, LANG, title_table
from pack_battle import bank_tables, table_rows, compress, checked, fighters
from drama_audio import cue_items, sound_bank
from drama_lips import read_amk, pack_track
from animation import amb_records, read_actions
from PIL import Image
from ui import OutlinedFont
HERE=Path(__file__).resolve().parents[1]
PAL='GOK GHS GHM VGT KLL TRX PIC TSH YMC RAD NAP GNY RCM FRZ 16G 17G 18G CEL SBM BRL BDK'.split()
FORMS={a:5 if a=='FRZ' else 4 if a=='CEL' else 3 if a in ('GOK','GHM','VGT','TRX','PIC') else 2 if a in ('GHS','KLL') else 1 for a in fighters}
BATTLE=('GOK','VGT','TRX','FRZ','CEL','GHM')
def group(seq):return '{'+','.join(map(str,seq))+'}'
def decl(c,rows,width=6):
    return 'static const '+c+'={\n'+'\n'.join(''.join(group(r)+',' for r in rows[i:i+width])for i in range(0,len(rows),width))+'\n};'
def write(path,lines):
    path.write_bytes(('\n'.join(lines)+'\n').encode('ascii'))
def tab(path,columns,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        csv.writer(f,delimiter='\t',lineterminator='\n').writerows([columns.split()]+list(rows))
def aliases(pal):
    return tuple([tuple(row) for row in group] for group in lookup('versus'))
def program(blob):
    s,= [bytes(v) for i,t,v in amb_records(blob) if v[:4]==b'#SPX']
    return s[struct.unpack_from('>I',s,20)[0]:]
def timeline(cpk):
    se=[];intro=[];final=[];events=[]
    for part in ('001','201'):
        for i in range(1,7 if part=='001' else 16):
            name='V%02d_%s'%(i,part)
            blob=cpk.read('PAC/CMN/DR/'+name+'.AMB')
            s=program(blob)
            # Unique audio thread before the general script library. The
            # 0xab event plays the cue and 0x2e sets the matching AMK.
            threads=s[:0x640].split(bytes.fromhex('951210400b76'))
            t=threads[2]
            tick=0;keys=[];mouth=[];selector=0
            for ip,op,v in calls(t,0,len(t)):
                if op>=0x300 and len(v)==1:tick+=v[0]
                elif op==0xab:
                    checked(v[0] in (6,8) and v[-1]==0,(name,v))
                    keys.append((tick,(v[0]-6)//2,v[1]))
                elif op==0x2e:mouth.append((tick,v[0],v[2]))
                elif op==0x225:selector+=1
            checked(keys==mouth,(name,keys,mouth))
            if part=='201':
                if i in (9,15):
                    checked(not keys,(name,keys))
                    final.append(65535)
                else:
                    checked(selector==2 and len(keys)==1 and keys[0][1:]==(0,None)
                            and t.count(bytes.fromhex('0820ac00'))==2,(name,keys))
                    subtitle=list(calls(threads[0],0,len(threads[0])))
                    checked(any(op==0x222 for _,op,v in subtitle) and
                            any(op>=0x300 and v==[keys[0][0]] for _,op,v in subtitle),name)
                    final.append(keys[0][0])
            else:
                for tick,side,num in keys:
                    checked(num is not None,(name,keys))
                    intro.append((i,tick,side,num))
            for tick,side,num in keys:events.append((name,tick,side,'VOX',num if num is not None else '172 + selector'))
            for tick,cr,w,v in cue_items(sound_bank(blob)):
                checked(v==1000 and w['nch']==1 and w['sfreq']==44100,(name,tick))
                # All stage effects are shared by both actors.
                se.append((i+(0 if part=='001' else 6),tick,w))
                events.append((name,tick,0,'SE',w['name']))
    return intro,final,se,events
def transform(cpk):
    out=[]
    for a in BATTLE:
        d=read_actions(cpk.read(f'PAC/CMN/CH/BC{a}/BC{a}M0.AMB'))
        for base in (1260,1772):
            for k in range(base,base+3):
                for e in d[k].events(7):
                    cat,cid=e.words[:2]
                    if cat in (1,2,3):out.append((fighters.index(a),k,e.frame,cat,cid))
    return out
def headers(root,pal,intro,final,se,events,forms):
    versus,pause,scene=aliases(pal)
    out=['/* Generated from 8213BD70, 8213BDC0, 821B28E8 and PAL Vxx_201 SPX. */',
        '#ifndef BL_VS_QUOTES_H','#define BL_VS_QUOTES_H',
        decl('unsigned char vs_final_pair[21][2]',versus),
        decl('unsigned char vs_round_pair[21][2]',pause),
        decl('unsigned char vs_number[21][3]',scene),
        'static const unsigned short vs_tick[16]='+group([65535]+final)+';',
        'static const unsigned char vs_form_count[21]='+group([FORMS[a] for a in fighters])+';',
        '''static inline unsigned vs_pair_index(const unsigned char pair[21][2],unsigned actor,unsigned rival){
    if(actor>=21||rival>=21)return 0;
    return pair[actor][0]==rival?1u:pair[actor][1]==rival?2u:0u;
}
static inline unsigned vs_quote(unsigned actor,unsigned rival){
    return vs_pair_index(vs_final_pair,actor,rival);
}
static inline unsigned vs_scene(unsigned actor,unsigned rival){
    return actor<21&&rival<21?vs_number[actor][vs_quote(actor,rival)]:0;
}
static inline unsigned vs_quote_tick(unsigned scene){return scene<16?vs_tick[scene]:65535u;}
#endif''']
    write(root/'vita/vs_quotes.h',out)
    tab(root/'tests/vs_pairs.tsv','actor rival selector scene tick round_selector',
        ((a,b,j,scene[i][j],final[scene[i][j]-1],k+1 if k!=2 else 0)
          for i,a in enumerate(fighters)for r,b in enumerate(fighters)
          for j in [versus[i].index(r)+1 if r in versus[i] else 0]
          for k in [pause[i].index(r)if r in pause[i]else 2]))
    tab(root/'tests/vs_spx.tsv','scene tick role type sound',events)
    tab(root/'tests/vs_transform.tsv','actor bsk frame group cue',forms)
    return [decl('unsigned short vs_opening[][4]',intro),
            decl('unsigned short vs_effect_keys[][3]',[(scene,t,i)for i,(scene,t,w)in enumerate(se)]),
            decl('unsigned short vs_transitions[][5]',forms)]

def captions(cpk,root):
    lines=[];texts=[]
    font=OutlinedFont(cpk,40)
    for lang in LANG:
        for i,a in enumerate(fighters):
            raw=cpk.read(f'PAC/{lang}/DR/NFX/VSEND_{a}.NFX')
            v=title_table(raw[struct.unpack_from('>I',raw,12)[0]:])
            checked(len(v)==3*FORMS[a],(a,lang,len(v)))
            for j,text in enumerate(v):texts.append((lang,a,j//3,j%3,text))
    chars=sorted(set(''.join(t[-1]for t in texts))-{' ','\n'})
    atlas=Image.new('RGBA',(512,512))
    checked(len(chars)<=144,chars)
    pages={s.gid:s.pixels() for s in font.bank}
    for i,c in enumerate(chars):
        glyph=font.glyphs[c]
        atlas.paste(pages[glyph.gid].crop(glyph.uv),(i%12*42+1,i//12*42+1))
    refs=[];stored={}
    for lang,a,form,sel,text in texts:
        if text in stored:refs.append(stored[text]);continue
        pos=len(lines);parts=text.split('\n')
        for no,line in enumerate(parts):
            dx=0;run=[]
            for ch in line.strip():
                if ch==' ':dx+=10;continue
                g=font.glyphs[ch];idx=chars.index(ch)
                run.append((idx,dx+g.bearing_x))
                dx+=g.bearing_x+g.advance-1
            scale=min(.80,892./max(1.,dx+6))
            y=505-33*(len(parts)-no)
            for i,x in run:
                d=(i,round((480+scale*(x-dx/2))*16),y,round(scale*40*16))
                checked(0<=min(d)<=max(d)<65536,d);lines.append(d)
        stored[text]=(pos,len(lines)-pos)
        refs.append(stored[text])
    first=[0]
    for code in fighters:first.append(first[-1]+3*FORMS[code])
    checked(len(lines)<=65535 and len(refs)==5*first[21],len(lines))
    write(root/'vita/vs_text.h',['/* VSEND actor captions from PAL NFX, SP UK DU FR IT. */',
        'static const unsigned short vs_begin[22]='+group(first)+';',
        decl('unsigned short vs_refs[][2]',refs,10),
        decl('unsigned short vs_run[][4]',lines,10)])
    tab(root/'tests/vs_text.tsv','locale actor form choice subtitle',texts)
    print(len(texts),'captions',len(lines),'glyph placements',len(chars),'distinct glyphs',flush=True)
    return atlas.tobytes()

def sound(cpk,path):
    raw=cpk.read(path)
    return {r['name']:table_rows(r['utf'])for r in table_rows(raw)if r['name']in ('SYNTH','CUE','SOUND_ELEMENT')}

def routes(t,cid):
    cue=next(x for x in t['CUE'] if x['id']==cid)
    syn={x['synname']:x for x in t['SYNTH']}
    waves={x['name']:x for x in t['SOUND_ELEMENT']}
    def visit(n,r,vol):
        if n in waves:
            if not 'silent' in n.lower() and not 'dummy' in n.lower():yield waves[n],r,vol
            return
        x=syn[n]
        r=x['issetname'].split('/')[-1].strip() or r
        for pth in x['lnkname'].splitlines():
            yield from visit(pth,r,vol*x['volume']//1000)
    yield from visit(cue['synth'],'',1000)

def pack_raw(r,stream):
    data=stream.read(r['name'])if r['stmflg'] else r['data']
    # Preserve the ten 48 kHz Cell inter-round performances at 48 kHz.
    count,rate=r['nsmpl'],r['sfreq']
    if rate!=48000:return compress(dict(r,data=data,stmflg=0))
    from cpk import utf_rows
    x,=utf_rows(data);blob=x['data']
    checked(blob[:8]==bytes.fromhex('8000002403120401') and
            struct.unpack_from('>IIH',blob,8)==(rate,count,500),r['name'])
    end=40+18*((count+31)//32)
    checked(len(blob)>=end and r['nch']==1,r['name'])
    out=bytearray(struct.pack('<Ihh',count,*struct.unpack_from('>hh',blob,24)))
    for i in range(40,end,18):
        step=1+struct.unpack_from('>H',blob,i)[0]
        checked(step<=32768,r['name'])
        out.extend(struct.pack('<H',step));out.extend(blob[i+2:i+18])
    return bytes(out)

def role(a,cid,route):
    if not route:return 0
    checked(a in ('GOK','GHM','CEL','FRZ') and route.startswith('trans_'),(a,cid,route))
    if route.startswith('trans_01'):return 0
    if a=='CEL' and cid==64 and route=='trans_03':return 2
    checked(route.startswith(('trans_02','trans_03')),route)
    return 1

def pack(cpk,out,image):
    intro,final,se,events=timeline(cpk)
    forms=transform(cpk)
    headers_out=headers(out,image,intro,final,se,events,forms)
    atlas=captions(cpk,out)
    audios=[]
    stream={l:Cpk(cpk.path.parent/f'STREAM_{l}.CPK')for l in ('US','JP')}
    def bank(items,lang,actor):
        head=[];data=bytearray()
        for id,clip,route,volume in sorted(items,key=lambda q:q[0]):
            raw=pack_raw(clip,stream[lang])
            gain_code={1000:0,800:1,699:2}[volume]
            head.append(struct.pack('<HHI',id+(gain_code<<14),clip['sfreq'],len(raw)))
            data.extend(raw)
            audios.append((actor,lang,id,clip['sfreq'],clip['nsmpl'],volume,route,clip['name']))
        checked(0<len(head)<=128 and len(data)<4*1024*1024,(actor,len(data),len(head)))
        return struct.pack('<I',len(head))+b''.join(head)+data
    extra=[]
    for i,(scene,t,w)in enumerate(se):
        if w['stmflg']:checked(stream['US'].read(w['name'])==stream['JP'].read(w['name']),w['name'])
        extra.append((i,w,'',1000))
    common=sound(cpk,'SOUND/CSB/CMN/BATTLE_COMMON_SE.CSB')
    for num in (12,13,57,72,84,85):
        paths=list(routes(common,num))
        # ID12/13 are explicit holes. 84 contains two simultaneous layers.
        checked(len(paths)=={12:0,13:0,84:2}.get(num,1),(num,len(paths)))
        for j,(r,h,v) in enumerate(paths):extra.append((num+100+j*100,r,h,v))
    chunks=[bank(extra,'US','FX')]
    speech=sorted({n for scene,t,side,n in intro}|set(range(150,175)))
    poses=[];keys=[];index=[0]
    for ai,actor in enumerate(fighters):
        wanted=set(speech)|{cue for who,k,t,g,cue in forms if who==ai and g==3}
        for lang in ('US','JP'):
            voice=sound(cpk,'SOUND/CSB/'+lang+'/BATTLE_'+actor+'_VOX.CSB')
            items=[]
            for cid in sorted(wanted):
                count=0
                for r,route,volume in routes(voice,cid):
                    n=role(actor,cid,route)
                    checked(r['sfreq'] in (22050,48000) and r['nch']==1,r['name'])
                    items.append((cid+256*n,r,route,volume))
                    count+=1
                checked(count,(actor,lang,cid))
            chunks.append(bank(items,lang,actor))
        for k,(ticks,track) in enumerate(read_amk(cpk.read(f'PAC/CMN/CH/BC{actor}/BATTLE_{actor}_VOX.AMK'))):
            if k not in wanted and k-230 not in wanted:continue
            for _,end,packed in pack_track([(0,ticks,track)]):
                poses.append((k,end,len(keys),len(keys)+len(packed)))
                keys.extend(packed)
        index.append(len(poses))
    checked(len(chunks)==43 and len(keys)<65536,len(keys))
    path=out/'build/data/versus.nau'
    tmp=path.with_suffix('.tmp')
    with tmp.open('wb')as f:
        f.write(struct.pack('<4s43I',b'VSB1',*map(len,chunks)))
        for chunk in chunks:f.write(chunk)
        f.write(atlas)
    os.replace(tmp,path)
    tab(out/'tests/vs_audio.tsv','actor lang key rate samples csbGain selector source',audios)
    write(out/'vita/vs_commands.h',['/* 60 Hz. Tables generated by tools/pack_versus.py. */']+headers_out)
    write(out/'vita/vs_lips.h',['/* BATTLE_*_VOX.AMK, plus 230 for secondary performances. */',
        'static const unsigned short vs_ranges[22]='+group(index)+';',
        decl('unsigned short vs_phonemes[][4]',poses),
        'static const unsigned short vs_keys[]={']+
        [','.join(map(str,keys[i:i+18]))+',' for i in range(0,len(keys),18)]+['};'])
    print('intro',len(intro),'final',sum(t!=65535 for t in final),'effects',len(se),'transform',len(forms))
    print(path.stat().st_size,'bytes',len(audios),'clips',len(poses),'mouth tracks',len(keys),'keys')
    print('Common',len(chunks[0]),'actor max',max(map(len,chunks[1:])))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)

    p.add_argument('--out',type=Path,default=HERE)
    args=p.parse_args()
    for part in ('build/data','tests','vita'):(args.out/part).mkdir(exist_ok=True,parents=True)
    pack(Cpk(args.cpk),args.out,None)
