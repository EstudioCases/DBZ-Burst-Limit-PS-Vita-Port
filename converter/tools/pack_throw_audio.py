"""Merge PAL BSK throw voices/effects into the resident BSE1 bank after pack_basic_audio.py."""
import argparse, os, struct
from pathlib import Path
from collections import Counter, defaultdict
from pack_basic_audio import (Cpk,amb_records,read_actions,checked,fighters,read_base,
                              tab,group,write,decl,lips,sound,routes,pack_raw)
SLOTS=(1500,1505,1506,2012,2017,2018)

def get_commands(cpk,scratch):
    wants=defaultdict(set)
    rows=[];keys=[];index=[];starts=[0]
    for i,f in enumerate(fighters):
        data=(scratch/(f+'_!M0.amb')).read_bytes()if scratch else cpk.read(f'PAC/CMN/CH/BC{f}/BC{f}M0.AMB')
        banks={n:read_actions(v)for n,_,v in amb_records(data) if v[:4]==b'#BSK'}
        def calls(action):
            return [(e.frame,e.mode,*e.words[:2])for e in action.events(7) if e.words[0]in(1,2,3)]
        for n,b in sorted(banks.items()):
            for k in SLOTS:
                if n==6 and f=='FRZ':
                    checked(calls(b[k])==calls(banks[5][k]),('FRZ form 2',k))
                    continue
                if n!=4 and not(n==5 and f=='FRZ'):
                    checked(k not in b or calls(b[k])==calls(banks[4][k]),(f,n,k))
                    continue
                who=k in (1506,2018)
                start=len(keys)
                for t,mode,kind,cid in calls(b[k]):
                    checked(0<=t<65536 and mode==2 and 0<=cid<136 and (not who or kind==3),(f,n,k,t,cid))
                    rows.append((f,n,k,t,kind,cid,int(who)))
                    if kind==1:wants[0].add(cid)
                    elif kind==2:
                        checked(f=='TRX',f)
                        wants[1+3*i].add(cid)
                    else:
                        for actor in range(len(fighters)) if who else (i,):
                            for j in (2,3):wants[3*actor+j].add(cid)
                    keys.append((t,(7 if kind==3 else kind+7)*4096+cid))
                index.append((k+(4096 if n==5 else 0),start,len(keys)))
        starts.append(len(index))
    checked(len(index)==132 and len(keys)<65536,'throw count')
    return wants,starts,index,keys,rows

def pack(cpk,src,root,scratch):
    for sub in ('vita','tests','build/data'):(root/sub).mkdir(parents=True,exist_ok=True)
    wants,starts,index,keys,rows=get_commands(cpk,scratch)
    raw=(src/'build/data/battle.nau').read_bytes()
    parts=read_base(raw)
    clips=[];added=0
    gains=[[0]*136 for _ in range(2)]
    for j in sorted(wants):
        f,lang,t=('COMMON','CMN','SE') if not j else (fighters[(j-1)//3],['CMN','US','JP'][(j-1)%3],'SE'if j%3==1 else'VOX')
        table=sound(cpk,'SOUND/CSB/'+lang+'/BATTLE_'+f+'_'+t+'.CSB')
        for cid in sorted(wants[j]):
            takes=list(routes(table,cid))
            if t=='VOX':takes=[x for x in takes if '_M1_'in x[0]['name']] or takes
            checked(takes,(f,lang,cid))
            items=[]
            for r,name,g in takes:
                rate=r['sfreq']
                checked(not r['stmflg'],r['name'])
                if t=='VOX':checked(rate==22050 and g==(800 if lang=='JP'else 1000),(f,lang,cid,g))
                else:
                    checked(0<g<=1000 and len(takes)==1 and (rate==44100 or (rate==22050 and g==1000)),r['name'])
                    gains[int(j!=0)][cid]=g
                items.append((rate,pack_raw(r,None)))
                clips.append((f,lang,cid,rate,r['nsmpl'],g,r['name']))
            if cid in parts[j]:
                checked(parts[j][cid]==items,('BSE1 differs',f,lang,cid))
            else:
                parts[j][cid]=items;added+=len(items)
    packed=[]
    for bank in parts:
        head=[];body=bytearray()
        for cid in sorted(bank):
            for rate,data in bank[cid]:
                head.append(struct.pack('<HHI',cid,rate,len(data)));body.extend(data)
        checked(0<len(head)<=128,len(head))
        packed.append(struct.pack('<I',len(head))+b''.join(head)+body)
    sizes=list(map(len,packed))
    checked(sizes[0]<=1048576 and max(sizes[1:])<=786432,sizes)
    total=struct.pack('<4s64I',b'BSE1',*sizes)+b''.join(packed)
    tab(root/'tests/throw_audio.tsv','actor bank bsk frame type cue victim',rows)
    tab(root/'tests/throw_clips.tsv','actor language cue rate samples gain name',clips)
    write(root/'vita/throw_audio.h',[
      '/* Generated from PAL #BSK 4 and FRZ #BSK 5/6. Depends on battle_map.h. */',
      'static const unsigned short throwOffset[22]='+group(starts)+';',
      decl('unsigned short throwGain[2][136]',gains),
      decl('BattleMotion throwMotion[]',index),decl('BattleEvent throwEvent[]',keys)])
    lips(cpk,total,(src/'vita/battle_map.h').read_text('ascii'),root/'vita/battle_lips.h',root/'tests/battle_lips.tsv')
    out=root/'build/data/battle.nau'; tmp=out.with_suffix('.tmp')
    tmp.write_bytes(total);os.replace(tmp,out)
    resident=[sizes[a]+max(sizes[a+1:a+3])for a in range(1,len(sizes),3)]
    print('Throw audio',len(index),'motions',len(keys),'events',Counter(k[4]for k in rows),'new clips',added)
    print('BSE1',len(total),'delta',len(total)-len(raw),'common',sizes[0],'max chunk',max(sizes),'max pair',sizes[0]+2*max(resident))
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('cpk',type=Path)
    a.add_argument('--root',type=Path,default=Path('.'))
    a.add_argument('--src',type=Path)
    a.add_argument('--scratch',type=Path)
    args=a.parse_args()
    pack(Cpk(args.cpk),args.src or args.root,args.root,args.scratch)
