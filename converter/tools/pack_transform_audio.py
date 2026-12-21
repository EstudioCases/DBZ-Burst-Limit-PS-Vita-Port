"""Recover the PAL model-commit spark and verify alternate transform takes."""
import argparse, csv, hashlib, struct
from pathlib import Path
from cpk import Cpk
from pack_battle import checked
from pack_versus import sound, routes, pack_raw, role


def pack(cpk,root):
    common=sound(cpk,'SOUND/CSB/CMN/BATTLE_COMMON_SE.CSB')
    (wave,tag,gain),=routes(common,86)
    checked(not tag and gain==1000 and not wave['stmflg'] and wave['sfreq']==44100
            and wave['nch']==1 and wave['nsmpl']==81408 and
            wave['name'].endswith('/Lon2_HenshinSpark_aif'),wave['name'])
    source=next(v['synth'] for v in common['CUE'] if v['id']==86)
    for node in common['SYNTH']:
        if node['synname'].startswith(source):
            checked(not node['dlytim'] and not node['pitch'] and node['volume']==1000,source)
    raw=pack_raw(wave,None)
    bank=struct.pack('<4sIHHI',b'SPK1',1,86,44100,len(raw))+raw
    checked(len(bank)==45816,len(bank))
    rows=[('CMN','COMMON',86,86,0,wave['sfreq'],wave['nsmpl'],gain,'',wave['name'])]
    for actor,cue,slot in [('FRZ',68,324),('CEL',64,576)]:
        for language in ('US','JP'):
            voice=sound(cpk,'SOUND/CSB/'+language+'/BATTLE_'+actor+'_VOX.CSB')
            selected=[(v,t,g)for v,t,g in routes(voice,cue)if cue+256*role(actor,cue,t)==slot]
            checked(len(selected)==(2 if actor=='FRZ' else 3 if language=='US' else 1),
                    (actor,language,len(selected)))
            if len(selected)>1:
                synth=next(x['synth']for x in voice['CUE']if x['id']==cue)
                nodes=[s for s in voice['SYNTH'] if s['synname'].startswith(synth)
                       and s['cmplxtype']==1 and len(s['lnkname'].splitlines())==len(selected)]
                checked(nodes,(actor,language,slot))
            for i,(v,t,g) in enumerate(selected):
                rows.append((language,actor,cue,slot,i,v['sfreq'],v['nsmpl'],g,t,v['name']))
    for path in ('tests','build/data'):(root/path).mkdir(parents=True,exist_ok=True)
    (root/'build/data/spark.nau').write_bytes(bank)
    with (root/'tests/transform_audio.tsv').open('w',encoding='utf-8',newline='')as f:
        writer=csv.writer(f,delimiter='\t',lineterminator='\n')
        writer.writerow('language actor cue bankKey take rate samples gain route source'.split())
        writer.writerows(rows)
    print('SPK1',len(bank),'bytes, SHA-256',hashlib.sha256(bank).hexdigest(),
          'verified voice variants',len(rows)-1)

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('cpk',type=Path)

    cli.add_argument('--root',type=Path,default=Path('.'))
    args=cli.parse_args()
    pack(Cpk(args.cpk),args.root)
