"""Supplementary PAL SPX actors and battle-only MUSO voices."""
from pathlib import Path
import struct,csv
import wave
import numpy as np
from cpk import Cpk
from drama_lips import read_amk
from pack_spx import actor,performances,events
from pack_versus import sound,routes,pack_raw
from piece_script import script,duration
import drama_audio as d
def table(path):
    with path.open('r',encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter='\t'))
def extra(c,tests,pal,rows):
    """C02_101 and C07_105 each have a pair of 0xAB play + 0x2E mouth calls."""
    gate=table(tests/'drama_gate.tsv')
    out={}
    for i,_,name,v in rows:
        src=script(c,name)
        for pos,t,ch,cid,si,group,key in events(src):
            ep=int(gate[i]['episode'])
            f,form=actor(ep,si)
            assert si==(ch-6)//2 and not group and key==cid and f in ('18G','VGT','TRX')
            amk=list(read_amk(c.read(f'PAC/CMN/CH/BC{f}/BATTLE_{f}_VOX.AMK')))
            assert amk[key][1] and t<duration(src)
            out.setdefault(name,[]).append((si,t,f,cid,amk[key]))
    assert set(out)=={'C02_101','C07_105'} and sum(map(len,out.values()))==4
    return out

def additional(c,lib,path,name,lang,values,report):
    """These orders have no overlaps. Respect original per-synth gains."""
    wav=path/f'{name}_{lang}.wav'
    with wave.open(str(wav),'rb') as src:pcm=np.frombuffer(src.readframes(src.getnframes()),dtype='<i2').copy()
    for slot,t,f,cid,_ in values:
        bank=sound(c,f'SOUND/CSB/{lang}/BATTLE_{f}_VOX.CSB')
        (ref,tag,gain),=performances(bank,f,cid,0)
        assert not tag and not ref['stmflg'] and gain in (800,1000)
        tmp=path/'extra.aax'
        tmp.write_bytes(ref['data'])
        mono=d.decode(lib,tmp,0,len(ref['data']),ref)
        at=800*t
        if at+len(mono)>len(pcm):pcm=np.pad(pcm,(0,at+len(mono)-len(pcm)))
        assert not pcm[at:at+len(mono)].any()
        pcm[at:at+len(mono)]=np.sign(mono)*(np.abs(mono)*gain//1000)
        report.writerow([name,lang,cid,t,at,len(mono),gain,'SPX 0xAB',f,ref['name'],0,ref['sfreq']])
    with wave.open(str(wav),'wb') as dst:
        dst.setparams((1,2,48000,len(pcm),'NONE','not compressed'));dst.writeframes(pcm.astype('<i2').tobytes())
    return len(pcm)

def muso(c,tests,stream,lang,tab):
    """601101..108 do not use AMB. 82182508: 225/227, 821A918C: delayed 226/228."""
    rows=table(tests/'drama_gate.tsv')
    story=table(tests/'story.tsv')
    events=[]
    for r in rows:
        n=int(r['id'])
        if n//100000!=6:continue
        chapter=int(r['episode']);side=int(r['side'])
        events.append((n,chapter,side,227 if n==601104 else 225))
        if n in (601102,601106):
            voice=226 if n==601102 else 228
            assert f'2048,{voice},600,600' in r['effects_resolved']
            events.append((n,chapter,side^(n==601106),voice))
    clips={}
    for n,ep,side,voice in events:
        s=story[ep-1]
        f=s[f'p{side+1}_code'];actor=int(s[f'p{side+1}'])
        bank=sound(c,f'SOUND/CSB/{lang}/BATTLE_{f}_VOX.CSB')
        (ref,tag,gain),=routes(bank,voice)
        assert ref['stmflg'] and ref['sfreq']==22050 and gain==(800 if lang=='JP' else 1000)
        assert (s['saga'] and f"{'SFC'[int(s['saga'])-1]}{int(s['intro_id'])%100000//1000:02d}_30{2-(voice%2)}_mix" in ref['name'])
        amk=list(read_amk(c.read(f'PAC/CMN/CH/BC{f}/BATTLE_{f}_VOX.AMK')))
        assert voice>=len(amk) or not amk[voice][1]
        raw=pack_raw(ref,stream)
        clips[actor*4+voice-225]=raw
        tab.writerow([n,lang,voice,600 if voice in (226,228) else 0,side,ref['nsmpl'],gain,'MUSO',f,ref['name'],1,ref['sfreq']])
    assert len(clips)==8
    return struct.pack('<I',len(clips))+b''.join(struct.pack('<HHI',i+(16384 if lang=='JP' else 0),22050,len(b))for i,b in sorted(clips.items()))+b''.join(b for i,b in sorted(clips.items()))
def trailer(c,tests,streams,rows,tab):
    data=[muso(c,tests,streams[l],l,tab) for l in ('US','JP')]
    lengths=[duration(script(c,k)) for _,_,k,_ in rows]
    print('MUSO banks',*[len(b)for b in data])
    return struct.pack('<4sII234H',b'PKD1',*map(len,data),*lengths)+b''.join(data)
