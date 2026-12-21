"""Repack the PAL SYSTEM/MENU cue graphs. No transcoding or original disk writes."""
from pathlib import Path
import argparse
import csv
import struct
from cpk import Cpk, utf_rows
from pack_battle import compress, checked

# Slot numbers in nat_audio.h. The PAL helper 8210C1A8 takes bank in r3,
# cue in r4. Each last column is an observed direct caller in the PAL image.
KEYS = (
    ("MOVE",0,1,0), ("ACCEPT",0,3,0),
    ("BACK",0,8,0), ("START",0,6,0),
    ("ADJUST",0,2,0), ("DENIED",0,9,0),
    ("WINDOW_IN",0,10,0), ("WINDOW_OUT",0,11,0),
    ("SUB_OK",0,4,0), ("MAIN_IN",2,1,0),
    ("MAIN_SCROLL",2,2,0), ("MAIN_OK",2,4,0),
    ("HEADING",2,11,0), ("PICK_IN",2,15,0),
    ("PICK_WINDOW",2,45,0), ("MAP_MOVE",2,47,0),
    ("MAP_ZOOM",2,49,0), ("MAP_ARC",2,55,0),
    ("MAP_IN",2,58,0), ("MAP_ON",2,48,0))
BANKS={0:"SYSTEM",2:"MENU"}

def table_rows(raw):
    # The PAL path normalizer changed trail byte 5C to 2F inside a few
    # CP932 strings. Only repair those exact pairs on decode failure.
    while True:
        try:
            return utf_rows(raw)
        except UnicodeDecodeError as err:
            old=err.object
            pair=old[err.start:err.start+2]
            if pair not in (b'\x95/',b'\x83/'):
                raise
            new=old[:err.start]+pair[:1]+b'\\'+old[err.start+2:]
            checked(old in raw,old)
            raw=raw.replace(old,new)

def tables(cpk, name):
    raw=cpk.read("SOUND/CSB/CMN/"+name+"_SE.CSB")
    return {r['name']:table_rows(r['utf']) for r in utf_rows(raw)
            if r['name'] in ('CUE','SYNTH','SOUND_ELEMENT')}

def resolve(t,cue):
    nodes={r['synname']:r for r in t['SYNTH']}
    waves={r['name']:r for r in t['SOUND_ELEMENT']}
    top=nodes[next(r['synth'] for r in t['CUE'] if r['id']==cue)]
    checked((top['syntype'],top['cmplxtype'],top['pitch'],top['dlytim'])==(1,0,0,0),cue)
    audible=[]
    for link in top['lnkname'].splitlines():
        child=nodes[link]
        checked((child['syntype'],child['pitch'],child['dlytim'])==(0,0,0),link)
        gain=child['volume']*top['volume']//1000
        if gain:
            source=waves[child['lnkname']]
            checked(0<gain<=1000 and source['sfreq']==44100,cue)
            audible.append((gain,source))
    checked(len(audible)==1,cue)
    return audible[0]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("cpk",type=Path)
    parser.add_argument("--out",type=Path,default=Path("build/data/interface.nau"))
    parser.add_argument("--report",type=Path,default=Path("tests/interface.tsv"))
    a=parser.parse_args()
    cpk=Cpk(a.cpk)
    t={i:tables(cpk,name) for i,name in BANKS.items()}
    gains=bytearray(b'UIS1')
    directory=bytearray(struct.pack('<I',len(KEYS)))
    payload=bytearray()
    report=[]
    for index,(key,bank,cue,pc) in enumerate(KEYS,1):
        gain,source=resolve(t[bank],cue)
        data=compress(source)
        gains.extend(struct.pack('<H',gain))
        directory.extend(struct.pack('<HHI',index,source['sfreq'],len(data)))
        payload.extend(data)
        report.append((index,'NAT_'+key,hex(pc),BANKS[bank],cue,gain,
                       source['name'],source['nsmpl'],len(data)))
    checked(resolve(t[2],2)==resolve(t[2],46),'MENU 2/46')
    data=gains+directory+payload
    checked(len(KEYS)==20 and len(data)<1048576,len(data))
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.report.parent.mkdir(parents=True,exist_ok=True)
    with a.report.open('w',encoding='utf-8',newline='') as f:
        csv.writer(f,delimiter='\t',lineterminator='\n').writerows(
            [('slot','key','pal_pc','bank','cue','gain','waveform','frames','bytes')]+report)
    tmp=a.out.with_suffix('.tmp')
    tmp.write_bytes(data)
    tmp.replace(a.out)
    print("UIS1",len(data),"bytes",len(report),"cues")

if __name__=="__main__":
    main()
