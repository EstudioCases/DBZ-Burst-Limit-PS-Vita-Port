"""Extrae las llamadas de voz 0xAB y de boca 0x2E de las 108 escenas PAL."""
from catalogue import lookup
import argparse, csv, hashlib, json, struct
from functools import lru_cache
from pathlib import Path
from animation import amb_records
from cpk import Cpk
from dialogue import calls
from drama_lips import SCENES,LANGUAGES,roles,read_amk,convert
from pack_battle import checked,compress
from pack_versus import sound,routes

CODES='GOK GHS GHM VGT KLL TRX PIC TSH YMC RAD NAP GNY RCM FRZ 16G 17G 18G CEL SBM BRL BDK'.split()
BEGIN=bytes.fromhex('1310400b')
END=bytes.fromhex('951210400b76')
MARK=bytes.fromhex('0120ab000280')
DIRECTORY=16+4*(108*2+1)


def events(src):
    # The scene controller contains one linear auxiliary coroutine in
    # every affected shot. Its WAIT helper is 102 bytes before THREAD.
    helper=struct.unpack_from('<I',src,42)[0]
    wait=helper-102
    if MARK not in src:return
    start=src.rfind(BEGIN,0,src.index(MARK))
    end=src.find(END,src.index(MARK))
    checked(36<=start<end<wait+36 and src.rfind(MARK)<end,(start,end,wait))
    code=list(calls(src,start,end))
    checked(code[0]==(start+4,helper,[]) and len(code)==1+3*src.count(MARK),code)
    t=0
    for i in range(1,len(code),3):
        (_,w,args),(pos,op,v),(_,lip,m)=code[i:i+3]
        checked(w==wait and len(args)==1 and 0<args[0] and op==0xab and lip==0x2e,(w,args,v,m))
        channel,cue,slot=v
        side,group,key=m
        checked(channel in (6,8) and slot==0 and 0<=cue==key<230 and
                side in (0,1) and group in (0,1),(v,m))
        t+=args[0]
        yield pos,t,channel,cue,side,group,key

def actor(episode,slot):
    return lookup('speakers')[episode-1][slot]

def performances(bank,code,cue,form0):
    # 821B4A30, 821B4B78: the trans_para source for this particular
    # command is actor 0, even when the audio channel belongs to actor 1.
    items=list(routes(bank,cue))
    if any(tag for _,tag,_ in items):
        checked(code=='FRZ' and cue in (45,54) and form0==0 and
                {tag for _,tag,_ in items}=={'trans_01_05_FRZ','trans_02'},(code,cue,form0))
        items=[x for x in items if x[1]=='trans_01_05_FRZ']
    checked(items,(code,cue))
    if len(items)>1:
        name=next(r['synth'] for r in bank['CUE'] if r['id']==cue)
        node=next(s for s in bank['SYNTH'] if s['synname']==name)
        checked(node['cmplxtype']==1 and len(node['lnkname'].splitlines())==len(items),(code,cue))
    return items

def write_tsv(path,columns,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        out=csv.writer(f,delimiter='\t',lineterminator='\n')
        out.writerow(columns.split())
        out.writerows(rows)

def build(cpk,script,root,out):
    @lru_cache(maxsize=4)
    def csb(code,lang):
        return sound(cpk,f'SOUND/CSB/{lang}/BATTLE_{code}_VOX.CSB')
    records=[]
    clips=[]
    chunks=[]
    for idx,scene in enumerate(SCENES):
        amb=cpk.read(f'PAC/CMN/DR/{scene}.AMB')
        src,=[bytes(data)for _,_,data in amb_records(amb)if data[:4]==b'#SPX']
        entries=list(events(src))
        info=script[scene]
        order=roles(info)
        tables=[actor(info['episode'],slot) for slot in (0,1)] if entries else []
        banks=[[],[]]
        last=[0,0]
        for pos,t,channel,cue,side,group,key in entries:
            who=(channel-6)//2
            speaker,state=tables[who]
            face,form=tables[side]
            checked(t<info['ticks'] and side in order and who in order,scene)
            if group:
                lipname='PAC/CMN/DR/AMK/DRAMA_'+scene+'_VOX.AMK'
            else:
                lipname=f'PAC/CMN/CH/BC{face}/BATTLE_{face}_VOX.AMK'
                if ((face in ('GOK','GHM') and form==2) or (face=='FRZ' and form==1)
                        or (face=='CEL' and form>=1)):key+=230
            amk=list(read_amk(cpk.read(lipname)))
            length,keys=amk[key] if key<len(amk) else (0,[])
            records.append((scene,idx,pos,t,channel,cue,speaker,state,side,order.index(side),
                            face,form,group,key,length,len(keys),lipname))
            for lang,l in enumerate(LANGUAGES):
                checked(t*800>=last[lang],(scene,t,'overlap'))
                for take,(wave,tag,gain) in enumerate(performances(csb(speaker,l),speaker,cue,tables[0][1])):
                    checked(wave['sfreq']==22050 and not wave['stmflg'] and gain in (1000,800),wave['name'])
                    raw=compress(wave)
                    ns=wave['nsmpl']
                    last[lang]=max(last[lang],t*800+(ns*320+146)//147)
                    checked(last[lang]<=info['ticks']*800 and t<16384,(scene,t))
                    banks[lang].append((t+(16384 if gain==800 else 0),raw))
                    clips.append((scene,idx,t,speaker,cue,l,take,ns,gain,tag,wave['name'],hashlib.sha256(raw).hexdigest()))
        for bank in banks:
            if not bank:
                chunks.append(b'')
                continue
            data=struct.pack('<I',len(bank))+b''.join(struct.pack('<HHI',key,22050,len(raw))for key,raw in bank)
            data+=b''.join(raw for _,raw in bank)
            checked(len(data)<=65536 and len(bank)<=12,(scene,len(data),len(bank)))
            chunks.append(data)
    offsets=[DIRECTORY]
    for b in chunks:offsets.append(offsets[-1]+len(b))
    result=struct.pack('<4s3I217I',b'SPV1',108,2,22050,*offsets)+b''.join(chunks)
    checked(len(records)==77 and len({r[0]for r in records})==33 and
            sum(bool(r[-2])for r in records)==74,(len(records),len(clips)))
    for folder in ('tests','vita'):(root/folder).mkdir(exist_ok=True,parents=True)
    file=root/'tests/spx.tsv'
    write_tsv(file,'scene id offset tick channel cue speaker state side cast face form group amk length keys path',records)
    write_tsv(root/'tests/spx_clips.tsv','scene id tick speaker cue lang take samples gain route wave sha256',clips)
    convert(cpk,script,root/'vita/drama_lips.h',root/'tests/drama_lips.tsv',file)
    with out.open('xb') as f:f.write(result)
    print(f'{len(records)} SPX orders, {len(clips)} takes, {max(map(len,chunks))} bytes largest scene')
    print('SPV1',len(result),hashlib.sha256(result).hexdigest())

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('cpk',type=Path)

    cli.add_argument('--json',type=Path,default=Path('tests/dialogue.json'))
    cli.add_argument('--root',type=Path,default=Path('.'))
    cli.add_argument('--out',type=Path,default=Path('spx.nau'))
    a=cli.parse_args()
    build(Cpk(a.cpk),json.loads(a.json.read_text('utf-8')),a.root,a.out)
