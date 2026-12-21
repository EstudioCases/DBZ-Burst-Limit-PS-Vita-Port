"""Convert authored PAL #BSK event 7 to low-cost native cues. No PCM transcoding."""
from pathlib import Path
import argparse, struct, os
from collections import defaultdict, Counter
from cpk import Cpk, utf_rows
from animation import read_actions
from pack_nat_audio import fighters, bank_tables

def checked(ok,item):
    if not ok: raise ValueError(item)

def table_rows(data):
    # Three PAL COMMON synth paths are stored with a backslash changed
    # to '/' inside CP932 double-byte characters. Repair only that lead
    # byte pair on a path that actually fails decoding. No edits to CSB.
    while True:
        try:return utf_rows(data)
        except UnicodeDecodeError as err:
            old=err.object
            pair=old[err.start:err.start+2]
            if pair not in (b'\x97/',b'\x8d/'):raise
            new=old[:err.start]+pair[:1]+b'\\'+old[err.start+2:]
            data=data.replace(old,new)

def clips(cpk,actor,kind,language,wanted):
    suffix='_VOX' if kind==3 else '_SE'
    table=bank_tables(cpk,language+'/BATTLE_'+actor+suffix)[2]
    cue={r['id']:r['synth'] for r in table_rows(table['CUE'])}
    nodes={r['synname']:r['lnkname'].splitlines() for r in table_rows(table['SYNTH'])}
    wave={r['name']:r for r in table_rows(table['SOUND_ELEMENT'])}
    for cid in sorted(wanted):
        stack=[cue[cid]]
        items=[]
        while stack:
            name=stack.pop()
            if name in wave and 'silent' not in name.lower():items.append(wave[name])
            stack.extend(reversed(nodes.get(name,())))
        if kind==3:
            # One actor's M1 performances, including alternate takes.
            # Cell JP has a few roles split over different performers.
            items=[e for e in items if '_M1_' in e['name']] or items
        if not items:
            checked((actor=='COMMON' and cid in (10,24,75)) or cid in (64,68),(actor,language,cid))
        for item in items:yield cid,item

def compress(r):
    rate,count=r['sfreq'],r['nsmpl']
    checked(not r['stmflg'] and r['nch']==1 and rate in (22050,44100) and count,r['name'])
    parts=utf_rows(r['data'])
    checked(len(parts)==1,r['name'])
    adx=parts[0]['data']
    end=40+18*((count+31)//32)
    checked(adx[:8]==bytes.fromhex('8000002403120401') and
            struct.unpack_from('>IIH',adx,8)==(rate,count,500) and len(adx)>=end,r['name'])
    packed=bytearray(struct.pack('<Ihh',count,*struct.unpack_from('>hh',adx,24)))
    for i in range(40,end,18):
        step=struct.unpack_from('>H',adx,i)[0]+1
        checked(step<=32768,r['name'])
        packed.extend(struct.pack('<H',step))
        packed.extend(adx[i+2:i+18])
    return bytes(packed)

def wanted_slot(k):
    return 1001<=k<=1100 or 1300<=k<=1479 or 1513<=k<=1612 or k==1664 or 1812<=k<=1991

def pack(cpk,out,vita,scratch=None,report=None):
    seen=defaultdict(set)
    actions=[]
    codes=[]
    offsets=[0]
    by_type=Counter()
    for actor,f in enumerate(fighters):
        path=f'PAC/CMN/CH/BC{f}/BC{f}M0.AMB'
        blob=(scratch/(f+'_!M0.amb')).read_bytes() if scratch else cpk.read(path)
        for k,a in sorted(read_actions(blob).items()):
            if not wanted_slot(k):continue
            base=len(codes)
            for e in a.events(7):
                kind,cid=e.words[:2]
                if kind not in (1,2,3):continue
                checked(e.frame<65536 and cid<4000 and e.mode==2,(f,k,e))
                # PAL 821A6530 separates the exclusive sound group from
                # the cue number by division and remainder with 1000.
                seen['COMMON' if kind==1 else f,kind].add(cid%1000)
                codes.append((e.frame,kind*4096+cid))
                by_type[kind]+=1
            if len(codes)>base:actions.append((k,base,len(codes)))
        offsets.append(len(actions))
        seen[f,3].update((33,47,54,64,68))
    checked(len(codes)<65536 and len(actions)<65536,len(codes))
    # Global effect bank, then per fighter effects and the two voice banks.
    chunks=[]
    counters=Counter()
    report_rows=['actor\tlanguage\tkind\tcue\trate\tsamples\tasset']
    def chunk(f,t,lang):
        raw=bytearray()
        rows=[]
        for cid,r in clips(cpk,f,t,lang,seen[f,t]):
            snd=compress(r)
            rows.append((cid,r['sfreq'],len(snd)))
            raw.extend(snd)
            counters[lang]+=1
            report_rows.append('\t'.join(map(str,(f,lang,t,cid,r['sfreq'],r['nsmpl'],r['name']))))
        checked(0<len(rows)<=128,(f,t,lang,len(rows)))
        chunks.append(struct.pack('<I',len(rows))+b''.join(struct.pack('<HHI',*r) for r in rows)+raw)
    chunk('COMMON',1,'CMN')
    for f in fighters:
        for t,lang in ((2,'CMN'),(3,'US'),(3,'JP')):chunk(f,t,lang)
    blob=struct.pack('<4s64I',b'BSE1',*map(len,chunks))+b''.join(chunks)
    tmp=out.with_suffix('.tmp')
    tmp.write_bytes(blob)
    os.replace(tmp,out)
    if report:report.write_text('\n'.join(report_rows)+'\n',encoding='utf-8')
    tables=['/* Generated from PAL #BSK / event 7 by pack_battle.py. */',
            'typedef struct { uint16_t slot,first,end; } BattleMotion;',
            'typedef struct { uint16_t frame,command; } BattleEvent;',
            'static const unsigned short battleOffset[22]={'+','.join(map(str,offsets))+'};']
    for typ,tag,items in [('BattleMotion','battleMotion',actions),('BattleEvent','battleEvent',codes)]:
        tables.append('static const '+typ+' '+tag+'[]={')
        for n in range(0,len(items),6):
            tables.append('    '+''.join('{'+','.join(map(str,t))+'},' for t in items[n:n+6]))
        tables.append('};')
    (vita/'battle_map.h').write_bytes(('\n'.join(tables)+'\n').encode())
    sizes=[len(chunks[a])+max(map(len,chunks[a+1:a+3])) for a in range(1,len(chunks),3)]
    print('motions',len(actions),'keys',by_type,'clips',counters)
    print('data',len(blob),'common',len(chunks[0]),'max total pair',sum(sorted(sizes)[-2:])+len(chunks[0]),'largest single chunk',max(map(len,chunks)))

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('cpk',type=Path)
    ap.add_argument('--out',type=Path,default=Path('build/data/battle.nau'))
    ap.add_argument('--vita',type=Path,default=Path('vita'))
    ap.add_argument('--scratch',type=Path)
    ap.add_argument('--report',type=Path)
    args=ap.parse_args()
    pack(Cpk(args.cpk),args.out,args.vita,args.scratch,args.report)
