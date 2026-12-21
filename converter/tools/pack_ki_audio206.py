"""Supplement the resident PAL banks for directional ki, follow-ups and ki grabs."""
import argparse, csv, hashlib, io, re, struct
from collections import Counter, defaultdict
from pathlib import Path
from pack_basic_audio import Cpk, checked, read_base, sound, routes, pack_raw, fighters
from animation import read_actions, amb_records
from drama_lips import read_amk, pack_track
from pack_form_audio import control, axis_values
from pack_versus import FORMS, decl, group

SLOTS=(*range(1100,1160),1501,1502,1507,1508,1509,1160)
M2=('GOK','GHM','FRZ','CEL')


def tsv(fields,rows):
    s=io.StringIO()
    csv.writer(s,delimiter='\t',lineterminator='\n').writerows([fields.split()]+list(rows))
    return s.getvalue().encode('utf-8')


def events(a):
    rows=[]
    for ev in a.events(7):
        kind,key=ev.words[:2]
        if kind in (1,2,3) or (not kind and 46<=key<=56):
            checked(ev.mode==2 and ev.frame<255 and key<4000,(a.slot,ev))
            rows.append((ev.frame,kind,key))
    return tuple(rows)


def actions(cpk):
    wanted=[set() for _ in range(64)]
    marks=[];keys=[];index=[];cache={}
    timelines=[(0,0,0)]
    for actor,f in enumerate(fighters):
        data=cpk.read(f'PAC/CMN/CH/BC{f}/BC{f}M0.AMB')
        banks={n:read_actions(v) for n,_,v in amb_records(data) if v[:4]==b'#BSK'}
        for air in (0,512):
            line=[]
            for base in SLOTS:
                # Nappa 1092/1672 is already covered by BSE1.
                if f=='NAP' and base==1160:
                    line.append(0)
                    continue
                slot=base+air
                seq=events(banks[4][slot]) if slot in banks[4] else ()
                for n,b in banks.items():
                    checked(n==4 or slot not in b or events(b[slot])==seq,(f,slot,n))
                if not seq and slot not in banks[4]:

                    line.append(0);continue
                cues=[];pulse=0
                for frame,kind,key in seq:
                    marks.append((f,slot,frame,kind,key))
                    if not kind:
                        checked(pulse==0,(f,slot,'second charge'))
                        pulse=frame+1;continue
                    if kind==1:wanted[0].add(key%1000)
                    elif kind==2:wanted[3*actor+1].add(key%1000)
                    else:
                        checked(key<160,(f,slot,key))
                        for lang in (2,3):wanted[3*actor+lang].add(key)
                    # Preserve the script command even if the CSB routes it
                    # to silence. The worker's exact-id lookup then returns NULL.
                    cues.append((frame,4096*kind+key))
                checked(cues==sorted(cues,key=lambda x:x[0]),(f,slot,'order'))
                if seq not in cache:
                    cache[seq]=len(timelines)
                    timelines.append((len(keys),len(cues),pulse))
                    keys.extend(cues)
                line.append(cache[seq])
            index.append(line)
    count=Counter(k for _,_,_,k,_ in marks)
    checked(sum(bool(x) for r in index for x in r)==640 and len(timelines)<256 and
            len(keys)<65536 and count=={0:520,1:486,2:536,3:586},count)
    print('BSK 640, timelines',len(cache),'events by kind',dict(count))
    code=['typedef struct { unsigned short first; unsigned char count,pulse; } Ki206Action;',
          decl('unsigned char ki206Index[42][66]',index,1),
          decl('Ki206Action ki206Actions[]',timelines),
          decl('BattleEvent ki206Events[]',keys)]
    return wanted,marks,code


def rocket_clips(data):
    checked(data[:4]==b'RKT1','rocket.nau')
    p=16;out={}
    for bank,n in enumerate(struct.unpack_from('<3I',data,4)):
        count,=struct.unpack_from('<I',data,p)
        pos=p+4+8*count
        for j in range(count):
            cid,rate,size=struct.unpack_from('<HHI',data,p+4+8*j)
            out[bank,cid]=(rate,data[pos:pos+size]);pos+=size
        checked(pos==p+n,'rocket.nau offsets')
        p+=n
    checked(p==len(data),'rocket.nau end')
    return out


def clips(cpk,arena,axis,wanted):
    root=arena/'build/data'
    stock=read_base((root/'battle.nau').read_bytes())
    rocket=rocket_clips((root/'rocket.nau').read_bytes())
    gain=re.search(r'formCommonGain\[136\]=\{([^}]+)',(arena/'vita/form_audio.h').read_text('ascii'))
    common=list(map(int,gain[1].split(',')))
    rows=[];head=[0];refs=[];buf=bytearray(8);waves={};amk=[set() for _ in fighters]
    sizes=[];levels=set();sources=Counter()
    for bank,ids in enumerate(wanted):
        actor=(bank-1)//3
        f='COMMON' if not bank else fighters[actor]
        part=(bank-1)%3 if bank else 0
        lang=('CMN','US','JP')[part]
        path=f"SOUND/CSB/{lang}/BATTLE_{f}_{'VOX' if part else 'SE'}.CSB"
        table=sound(cpk,path)
        ctl={'':31}
        if part and f in M2:
            ctl=control(cpk.read(path),f,axis,{sid for cid in ids for _,sid,_ in routes(table,cid)})
        used=0
        for cid in sorted(ids):
            rr=list(routes(table,cid))
            if not rr:
                checked(not bank and cid==24 and cid not in stock[0],(f,lang,cid))
                cue=next(x for x in table['CUE'] if x['id']==cid)
                syn=next(x for x in table['SYNTH'] if x['synname']==cue['synth'])
                checked('silent' in syn['lnkname'].lower(),'COMMON 24')
                continue
            masks=[]
            for r,route,level in rr:
                rate=r['sfreq']
                checked(not r['stmflg'] and r['nch']==1,(f,cid))
                raw=pack_raw(r,None)
                if cid in stock[bank]:
                    checked((rate,raw) in stock[bank][cid],(f,lang,cid,'BSE1'))
                    if not bank:checked(common[cid]==level,('COMMON gain',cid))
                    source='battle.nau'
                elif f=='16G' and (part,cid) in rocket:
                    checked(rocket[part,cid]==(rate,raw),(f,lang,cid,'RKT1'))
                    source='rocket.nau'
                else:
                    checked(bank>0 and rate in (22050,44100) and len(rr)<=2,(f,cid,rate))
                    if part:
                        checked(rate==22050 and level==(800 if lang=='JP' else 1000),(f,lang,cid,level))
                        amk[actor].add(cid)
                    elif level!=1000:levels.add((f,cid,level))
                    mask=ctl[route]
                    checked(0<mask<=31,(f,cid,mask));masks.append(mask)
                    old=next(((k,ix)for k,ss in stock[bank].items()for ix,s in enumerate(ss)
                              if s==(rate,raw)),None)
                    if old:
                        # Reuse a resident descriptor without consuming a
                        # random take or replacing its AMK track.
                        offset=0
                        k,ix=old
                        alias=sum(len(group)for src,group in stock[bank].items()if src<k)+ix+1
                        checked(alias<=128,(f,cid,alias))
                        source='battle.nau:'+str(k)
                    else:
                        alias=0
                        offset=waves.get(raw)
                        if offset is None:
                            offset=len(buf);buf.extend(raw);waves[raw]=offset
                        used+=len(raw)
                        source='ki219.nau'
                    refs.append((offset,r['nsmpl'],cid,int(rate==22050),mask,alias))
                rows.append((f,lang,cid,source,rate,r['nsmpl'],level,ctl[route],r['name']))
                sources[source.split(':')[0]]+=1
            if masks:
                for form in range(FORMS[f]):
                    checked(sum((x>>form)&1 for x in masks)==1,(f,lang,cid,masks,form))
        if bank:
            head.append(len(refs));sizes.append(used)
    checked(levels=={('FRZ',13,800)},levels)
    checked(len(refs)<65536 and len(head)==64,'KI61 arrays')
    maxclips=max(head[i+1]-head[i]+head[i+j+1]-head[i+j] for i in range(0,63,3)for j in (1,2))
    peak=max(sizes[i]+sizes[i+j] for i in range(0,63,3)for j in(1,2))
    struct.pack_into('<4sI',buf,0,b'KI61',len(buf))
    print('KI61',len(buf),'SHA256',hashlib.sha256(buf).hexdigest())
    print('Sources',dict(sources),'unique extra ADX',len(waves),'max per side',peak,'bytes',maxclips,'descriptors')
    code=[f'enum {{ KI206_BYTES={len(buf)}, KI206_SIDE={maxclips}, KI206_LIMIT={peak} }};',
          'typedef struct { unsigned offset,samples; unsigned char id,slow,mask,alias; } Ki206Wave;',
          'static const unsigned short ki206Start[64]='+group(head)+';',
          decl('Ki206Wave ki206Wave[]',refs,3)]
    return bytes(buf),code,rows,amk


def lips(cpk,amk):
    out=[0];rows=[];keys=[]
    for f,ids in zip(fighters,amk):
        tracks=list(read_amk(cpk.read(f'PAC/CMN/CH/BC{f}/BATTLE_{f}_VOX.AMK')))
        if f in M2:ids=ids|{cid+230 for cid in ids}
        for cid in sorted(ids):
            n,c=tracks[cid]
            if not c:continue
            (_,stop,track),=pack_track([(0,n,c)])
            rows.append((cid,stop,len(keys),len(keys)+len(track)))
            keys.extend(track)
        out.append(len(rows))
    checked(len(keys)<65536 and len(rows)<256,'AMK size')
    print('AMK',len(rows),'tracks',len(keys),'keys')
    return ['static const unsigned char ki206Face[22]='+group(out)+';',
            decl('unsigned short ki206Lip[][4]',rows),
            'static const unsigned short ki206Keys[]={',
            *[','.join(map(str,keys[i:i+16]))+',' for i in range(0,len(keys),16)],'};']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cpk',type=Path)
    parser.add_argument('--arena',type=Path,default=Path('.'))
    parser.add_argument('--out',type=Path,default=Path('.'))
    parser.add_argument('--check',action='store_true')
    a=parser.parse_args()
    axis=axis_values()
    cpk=Cpk(a.cpk)
    wanted,marks,code=actions(cpk)
    bank,clipdef,rows,amk=clips(cpk,a.arena,axis,wanted)
    code=['/* Generated from PAL #BSK 7, CSB and AMK by tools/pack_ki_audio206.py. */',
          *code,*clipdef,*lips(cpk,amk)]
    for file,value in [('build/data/ki219.nau',bank),('vita/ki206.h',('\n'.join(code)+'\n').encode('ascii')),
                       ('tests/ki206_events.tsv',tsv('actor bsk frame type cue',marks)),
                       ('tests/ki206_clips.tsv',tsv('actor lang cue source rate samples gain mask path',rows))]:
        target=a.out/file
        if a.check:checked(target.read_bytes()==value,file)
        else:
            target.parent.mkdir(parents=True,exist_ok=True)
            tmp=target.with_suffix('.tmp')
            tmp.write_bytes(value);tmp.replace(target)
        print('checked' if a.check else 'wrote',file)
if __name__=='__main__':main()
