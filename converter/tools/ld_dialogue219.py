"""Local/offline Drama Pieces, PAL voice variants, subtitle and AMK tracks."""
from pathlib import Path
import argparse, csv, io, re, struct
from functools import lru_cache
import live_cards219 as ld
from live_cards219 import ACTORS, ROOT, Raw, scene_name, pm
import piece_script as ps
from piece_text import LANGS, OutlinedFont
from drama_lips import read_amk, pack_track, utf_rows
import dialogue as dr
CODES=pm.ds.CODES


def gcname(img,owner,partner):
    i=CODES.index(owner)
    j=CODES.index(partner)
    pair=[[9, 6], [6, 4], [6, 0], [5, 0], [16, 8], [3, 7], [1, 2], [8, 17], [7, 0], [10, 20], [12, 15], [12, 13], [11, 20], [11, 17], [4, 16], [14, 255], [4, 8], [13, 19], [3, 14], [0, 3], [0, 1]][i]
    return f'{partner}_{i+1 if j in pair else 0:02d}'

def gcplan(s,sub,ticks):
    # Secondary SPX thread. Silence in a generic GC bank does not
    # authorize using another pair's response.
    calls=list(dr.calls(s,36,len(s)))
    wait=calls[0][1]-102
    time=0;voice=[];lip=[];reply=[];count=0
    for _,op,args in calls:
        if op==wait+102:time=0;count+=1
        if count>3:break
        if op==wait:time+=args[0]
        if op==0xab:voice.append((time,args))
        if op==0x2e:lip.append((time,args))
        if op==0xae:reply.append((time,args))
    cue,=sub
    t,i=cue['start'],cue['id']
    assert voice==[(t,[9,i,0])] and lip==[(t,[16,1,i])],(voice,lip,cue)
    if i==16:assert not reply
    else:assert reply==[(ticks,[0,i+1,30])],reply
    return i,t,0 if not reply else ticks+reply[0][1][2]

def plan(c,img):
    ch={n:v for _,n,name,v in ps.picks(ROOT/'tests')}
    names=sorted({gcname(img,a,b) for a in ACTORS for b in ACTORS})
    assert len(names)==62
    gc=[[names.index(gcname(img,a,b)) for b in ACTORS] for a in ACTORS]
    group={};slots=[];takes=[];effects=[]
    for code in ld.ids():
        key=scene_name(code)
        if code in ch and ch[code]==key:
            slots.append(255)
            continue
        s=ps.script(c,key)
        ticks=ps.duration(s)
        sub=dr.subtitles(s,{"idx":range(256)},ticks)
        if code//1000 in (450,451,452,453):
            rule=gcplan(s,sub,ticks)
            seq=names
            tag=rule
        else:
            rule=None
            seq=[key+'_'+act for act in ACTORS] if code in (104105,212103,312101,313101) else [key]
            tag=code
        if tag not in group:
            group[tag]=len(takes)
            takes.extend((key,v,sub,rule) for v in seq)
        slots.append(len(effects))
        effects.append((code,key,ticks,group[tag],len(seq)))
    assert len(slots)==101 and slots.count(255)==73 and len(effects)==28 and len(takes)==531
    return slots,gc,effects,takes

def cues(c,v,is_gc,lang):
    path=f'PAC/{lang}/DR/VOX/'+('GC/' if is_gc else '')+f'DRAMA_{v}_VOX.CSB'
    row,=[r for r in utf_rows(c.read(path)) if r['name']=='CUE']
    return {q['id']:q['udata'] for q in utf_rows(row['utf']) if not q['name'].lower().startswith('dummy')}

def takes_info(c,takes):
    @lru_cache(None)
    def read(v,g):
        t=ps.tables(c,('GC/' if g else '')+v)
        bank=list(read_amk(c.read('PAC/CMN/DR/AMK/'+('GC/' if g else '')+'DRAMA_'+v+'_VOX.AMK')))
        us,jp=[cues(c,v,g,m)for m in ('US','JP')]
        assert us==jp
        return t,bank,us
    for key,v,sub,rule in takes:
        t,ak,src=read(v,bool(rule))
        nfx=[(e['start'],e['end'],[t[lang][e['id']] for lang in LANGS]) for e in sub]
        if rule:
            i,when,reply=rule
            assert i in src and (not reply or ((i+1 in src)==(v[-2:]!='00')))
            items=[(i,when,16)]
            if reply and i+1 in src:items.append((i+1,reply,0))
        else:
            items=[]
            for i,attr in src.items():
                m=re.fullmatch(r'(\d+)(?:_SP)?(?:_([1-4]))?',attr)
                if not m:
                    # First RAD breath in S01_106 has a second owner suffix.
                    assert (key,i,attr)==('S01_106',0,'19_1_1')
                    m=re.fullmatch(r'(\d+)_([1-4])_1',attr)
                items.append((i,int(m[1]),(0,0,1,16,32)[int(m[2]or 0)]))
        tracks=[]
        for role in (0,1,16,32):
            seq=sorted((tick,*ak[i])for i,tick,r in items if r==role and not(rule and role==0))
            tracks.append(pack_track(seq))
        yield nfx,tracks,sorted(items,key=lambda q:q[1])
