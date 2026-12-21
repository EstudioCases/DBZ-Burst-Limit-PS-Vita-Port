"""Add PAL common motions and contact cues to BSE1 while retaining the R167 clips."""
import argparse, csv, struct, os
from collections import defaultdict, Counter
from pathlib import Path
from cpk import Cpk
from animation import read_actions, amb_records
from pack_battle import checked, fighters
from pack_versus import sound, routes, pack_raw, tab, decl, group, write
from battle_lips import convert as lips

def selectors():
    return {8: 70, 520: 70, 11: 73, 523: 73, 14: 70, 526: 70, 17: 70, 529: 70}, [(1, 4, 60), (13, 2, 30), (15, 5, 100), (15, 5, 100), (0, 0, 0), (13, 2, 30)]

def commands(cpk,scratch,dash,folder):
    cmn=read_actions(cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB'),3)
    want=defaultdict(set)
    rows=[];index=[];groups={}; starts=[0];keys=[]; kinds=Counter()
    for i,f in enumerate(fighters):
        data=(scratch/(f+'_!M0.amb')).read_bytes()if scratch else cpk.read(f'PAC/CMN/CH/BC{f}/BC{f}M0.AMB')
        banks={n:read_actions(v)for n,_,v in amb_records(data) if v[:4]==b'#BSK'}
        base=dict(cmn);base.update(banks[4])
        for form in range(5):
            overlay=banks.get(4+form,{}) if form else base
            for k,action in sorted(overlay.items()):
                if k>=1000:continue
                values=[(0,1,dash[k],'state')]if k in dash else []
                for e in action.events(7):
                    kind,cid=e.words[:2]
                    if kind not in (1,2,3):continue
                    checked(kind!=2 and cid<1000 and e.mode==2,(f,k,e))
                    values.append((e.frame,kind,cid,'BSK'))
                if not values and not (form and k in base and any(e.words[0]in(1,2,3)for e in base[k].events(7))):continue
                entry=[]
                for frame,kind,cid,src in values:
                    # 141 is already in VSB1 with all logical form variants.
                    op=6 if kind==1 else 4 if cid==141 else 7
                    if op!=4:want['COMMON' if op==6 else f].add(cid)
                    entry.append((frame,op*4096+cid))
                    rows.append((f,form,k,frame,kind,cid,src))
                    kinds[src,kind]+=1
                entry=tuple(entry)
                if entry not in groups:
                    groups[entry]=len(keys),len(entry)
                    keys.extend(entry)
                index.append((form*1024+k,*groups[entry]))
        starts.append(len(index))
    checked(len(keys)<65536 and len(index)<65536 and max(q[2] for q in index)<256,'basic size')
    tab(folder/'basic_audio.tsv','actor override bsk frame type cue source',rows)
    print('Basic audio',len(index),'motions in base + form overrides,',len(keys),'unique keys,',kinds)
    return want,starts,index,keys

def read_base(data):
    checked(data[:4]==b'BSE1','Expected battle.nau')
    p=260;out=[]
    for size in struct.unpack_from('<64I',data,4):
        count=struct.unpack_from('<I',data,p)[0]
        pos=p+4+8*count; bank=defaultdict(list)
        for i in range(count):
            cid,rate,n=struct.unpack_from('<HHI',data,p+4+8*i)
            bank[cid].append((rate,data[pos:pos+n]))
            pos+=n
        checked(pos==p+size and pos<=len(data),'BSE1 bounds')
        out.append(bank)
        p=pos
    checked(p==len(data),'BSE1 trailing bytes')
    return out

def pack(cpk,root,src,scratch):
    for name in ('vita','build/data','tests'):(root/name).mkdir(exist_ok=True,parents=True)
    dash,voices=selectors()
    wants,starts,index,keys=commands(cpk,scratch,dash,root/'tests')
    wants['COMMON'].update([0,1,2,3,4,5,6,7,17,18,19,20,21,22,26,37,54,55,65,77,81,83])
    contact={j for first,n,pct in voices for j in range(first,first+n)}-{14} # dummy
    checked(contact=={1,2,3,4,13,15,16,17,18,19},contact)
    contact.add(20) # 40020 is a scripted graphic with a literal VOX 20.
    original=(src/'build/data/battle.nau').read_bytes()
    parts=read_base(original)
    clips=[];levels=[0]*136;langs=['US','JP']
    for i,f in enumerate(['COMMON']+list(fighters)):
        for lang in (langs if i else ['CMN']):
            where=2+3*(i-1)+langs.index(lang) if i else 0
            bank=parts[where]
            table=sound(cpk,'SOUND/CSB/'+lang+'/BATTLE_'+f+('_VOX' if i else '_SE')+'.CSB')
            if i:checked(not list(routes(table,14)),(f,lang,'expected dummy 14'))
            for cid in sorted(wants[f]|(contact if i else set())):
                takes=list(routes(table,cid))
                if i:takes=[x for x in takes if '_M1_' in x[0]['name']] or takes
                checked(takes,(f,lang,cid))
                items=[]
                for r,name,g in takes:
                    rate=r['sfreq']
                    if not i:
                        checked(len(takes)==1 and rate==44100 and 0<g<=1000,(cid,g,rate))
                        levels[cid]=g
                    else:
                        checked(g==(800 if lang=='JP' or (f=='VGT' and cid==44)else 1000),(f,lang,cid,g))
                        checked(rate==22050 or (f,lang,cid,rate)==('GHM','US',104,48000),(f,lang,cid,rate))
                    checked(not r['stmflg'],r['name'])
                    items.append((rate,pack_raw(r,None)))
                    clips.append((f,lang,cid,rate,r['nsmpl'],g,r['name']))
                if cid in bank:
                    checked(bank[cid]==items,('BSE1 clip differs from supplied disc',f,lang,cid))
                else: bank[cid]=items
    packed=[]
    for bank in parts:
        head=[]; body=bytearray()
        for cid in sorted(bank):
            for rate,raw in bank[cid]:
                head.append(struct.pack('<HHI',cid,rate,len(raw)))
                body.extend(raw)
        checked(0<len(head)<=128,len(head))
        packed.append(struct.pack('<I',len(head))+b''.join(head)+body)
    sizes=list(map(len,packed))
    checked(max(sizes)<=1048576,sizes)
    total=struct.pack('<4s64I',b'BSE1',*sizes)+b''.join(packed)
    tab(root/'tests/basic_clips.tsv','actor language cue rate samples gain name',clips)
    write(root/'vita/basic_audio.h',[
      '/* Generated from BCCMN#3, M0#4..8 and PAL audio dispatch. */',
      'typedef struct { unsigned short slot,first,count; } BasicMotion;',
      'static const unsigned short basicOffset[22]='+group(starts)+';',
      'static const unsigned short basicGain[136]='+group(levels)+';',
      decl('unsigned char basicRoll[6][3]',voices),
      decl('BasicMotion basicMotion[]',index),decl('BattleEvent basicEvent[]',keys)])
    lips(cpk,total,(src/'vita/battle_map.h').read_text('ascii'),root/'vita/battle_lips.h',root/'tests/battle_lips.tsv')
    out=root/'build/data/battle.nau'
    tmp=out.with_suffix('.tmp')
    tmp.write_bytes(total)
    os.replace(tmp,out)
    resident=[sizes[a]+max(sizes[a+1:a+3]) for a in range(1,len(sizes),3)]
    print('BSE1',len(total), 'delta',len(total)-len(original),'common',sizes[0],'max chunk',max(sizes),
          'max pair incl mirror',sizes[0]+2*max(resident))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)

    p.add_argument('--root',type=Path,default=Path('.'))
    p.add_argument('--src',type=Path,help='Arena directory with base BSE1 and battle_map.h')
    p.add_argument('--scratch',type=Path,help='M0 cache for repeated runs')
    a=p.parse_args()
    pack(Cpk(a.cpk),a.root,a.src or a.root,a.scratch)
