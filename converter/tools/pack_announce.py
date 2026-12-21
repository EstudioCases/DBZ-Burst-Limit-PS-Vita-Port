"""Convert the two PAL announcer CSB/CPK banks to native ANN1, lossless ADX repacking."""
from pathlib import Path
import struct
import argparse
import csv
from cpk import Cpk,utf_rows
from pack_battle import checked,compress

# Announcer ids actually selected by PAL phases 1, 2, 3 and 11.
# Phase 3 uses indices 0..4 and 7..8 for combat endings.
IDS=(*range(3,19),20,21,23,24,26,48,49)

def bank(cpk,language,rows):
    streams=Cpk(cpk.path.parent/('STREAM_'+language+'.CPK'))
    folder='SOUND/CSB/'+language+'/CALL_ANNOUNCE_VOX.CSB'
    table={r['name']:utf_rows(r['utf'])for r in utf_rows(cpk.read(folder)) if r.get('utf')}
    entries={r['id']:r for r in table['CUE']}
    nodes={r['synname']:r for r in table['SYNTH']}
    sounds={r['name']:r for r in table['SOUND_ELEMENT']}
    header=bytearray(struct.pack('<I',len(IDS)))
    payload=bytearray()
    for cue in IDS:
        e=entries[cue]
        node=nodes[e['synth']]
        checked((node['syntype'],node['cmplxtype'],node['volume'],node['dlytim'],node['pitch'])==(0,0,1000,0,0),e)
        item=sounds[node['lnkname']]
        aax=streams.read(item['name']) if item['stmflg'] else item['data']
        checked(item['sfreq']==(44100 if language=='JP' else 22050),item['name'])
        part=compress(dict(item,stmflg=0,data=aax))
        header.extend(struct.pack('<HHI',cue,item['sfreq'],len(part)))
        payload.extend(part)
        rows.append((language,cue,e['name'],item['name'],item['sfreq'],item['nsmpl'],len(part)))
    print(language,len(IDS),'cues',len(header)+len(payload),'bytes')
    return header+payload

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('cpk',type=Path)

    parser.add_argument('--out',type=Path,default=Path('build/data/announce.nau'))
    parser.add_argument('--report',type=Path,default=Path('tests/announce.tsv'))
    args=parser.parse_args()
    cpk=Cpk(args.cpk)
    rows=[]
    parts=[bank(cpk,lang,rows) for lang in ('US','JP')]
    data=struct.pack('<4sII',b'ANN1',len(parts[0]),len(parts[1]))+b''.join(parts)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    with args.report.open('w',encoding='utf-8',newline='') as f:
        csv.writer(f,delimiter='\t',lineterminator='\n').writerows(
            [('language','cue','name','file','rate','samples','bytes')]+rows)
    tmp=args.out.with_suffix('.tmp')
    tmp.write_bytes(data)
    tmp.replace(args.out)
    print('ANN1',len(data),'bytes')
if __name__=='__main__':main()
