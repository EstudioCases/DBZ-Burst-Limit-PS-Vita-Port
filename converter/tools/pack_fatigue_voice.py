"""Reproduce the 21 PAL exhaustion voices for each language and 25 #AMK tracks."""
from pathlib import Path
import argparse, csv, hashlib, io, struct
from pack_basic_audio import Cpk, checked, read_base, sound, routes, pack_raw, fighters
from drama_lips import read_amk,pack_track


def convert(cpk,battle):
    data=[];samples=[];rows=[];keys=[]
    lines=io.StringIO()
    writer=csv.writer(lines,delimiter='\t',lineterminator='\n')
    writer.writerow('actor lang cue samples gain1000 lip140 lip370 reused_from_other_id name'.split())
    for i,code in enumerate(fighters):
        amk=list(read_amk(cpk.read(f'PAC/CMN/CH/BC{code}/BATTLE_{code}_VOX.AMK')))
        for x in (140,370):
            if x>=len(amk):continue
            duration,marks=amk[x]
            _,stop,words=pack_track([(0,duration,marks)])[0]
            checked(words and words[0]<16,(code,x,words))
            rows.append((stop,len(keys),len(keys)+len(words)))
            keys.extend(words)
        for lang,key in enumerate(('US','JP')):
            name=f'SOUND/CSB/{key}/BATTLE_{code}_VOX.CSB'
            route,=routes(sound(cpk,name),140)
            r,ctl,level=route
            checked(not ctl and not r['stmflg'] and r['sfreq']==22050 and
                    level==(800 if lang else 1000),name)
            raw=pack_raw(r,None)
            other=battle[2+3*i+lang]
            checked(140 not in other,(code,key,'140 already present'))
            alias=next((cid for cid,group in other.items() if (22050,raw) in group),-1)
            writer.writerow((code,key,140,r['nsmpl'],level,amk[140][0],amk[370][0] if len(amk)>370 else 0,alias,r['name']))
            data.append(struct.pack('<IHHI',1,140,22050,len(raw))+raw)
            samples.append(r['nsmpl'])
    checked(len(data)==42 and len(rows)==25 and max(samples)<65536,'unexpected PAL version')
    sizes=[len(v) for v in data]
    payload=struct.pack('<4s42I',b'FTV1',*sizes)+b''.join(data)
    indices=[];j=0
    for actor in fighters:
        indices.append(j);j+=1+(actor in ('GOK','GHM','FRZ','CEL'))
    checked(j==len(rows),'lip directory')
    table='''/* tools/pack_fatigue_voice.py, VOX 140. BSK loops do not retrigger this cue. */
#ifndef BL_FATIGUE_VOICE
#define BL_FATIGUE_VOICE
enum { FATIGUE_VOICE_BYTES=%d };
static const unsigned short fatigueSamples[42]={%s};
static const unsigned char fatigueLipDir[22]={%s};
static const unsigned short fatigueLipRow[25][3]={
%s};
static const unsigned short fatigueLipKeys[]={
%s};
static int fatigue_lip(unsigned actor,unsigned id,unsigned tick){
    const unsigned short *row;
    unsigned i,k;
    if(actor>=21u||(id!=140u&&id!=370u))return -1;
    i=fatigueLipDir[actor]+(id==370u);
    if(i>=fatigueLipDir[actor+1])return -1;
    row=fatigueLipRow[i];
    if(tick>=row[0])return -1;
    for(k=row[1];k+1<row[2]&&(fatigueLipKeys[k+1]>>4)<=tick;++k);
    return fatigueLipKeys[k]&15;
}
#endif
'''%(len(payload),','.join(map(str,samples)),','.join(map(str,indices+[j])),
        ''.join('{%d,%d,%d},\n'%r for r in rows),
        ''.join(','.join(map(str,keys[i:i+16]))+',\n' for i in range(0,len(keys),16)))
    print('FTV1:',len(data),'clips,',len(rows),'AMK tracks,',len(keys),'keys, max pair B',max(sizes)*2)
    print(len(payload),'bytes SHA256',hashlib.sha256(payload).hexdigest())
    return payload,table.encode('ascii'),lines.getvalue().encode('utf-8')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('cpk',type=Path)

    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--battle',type=Path)
    parser.add_argument('--check',action='store_true')
    a=parser.parse_args()
    original=read_base((a.battle or a.root/'build/data/battle.nau').read_bytes())
    outputs=convert(Cpk(a.cpk),original)
    for name,value in zip(('build/data/fatigue.nau','vita/fatigue_voice.h','tests/fatigue_voice.tsv'),outputs):
        target=a.root/name
        if a.check:
            checked(target.read_bytes()==value,target)
        else:
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as f:f.write(value)
        print('checked' if a.check else 'created',name)


if __name__=='__main__':
    main()
