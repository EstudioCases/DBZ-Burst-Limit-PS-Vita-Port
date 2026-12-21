"""Read the four BGSHIFT clips from PAL and pack their original ADX frames."""
import argparse
import hashlib
from pathlib import Path
import struct
from animation import read_actions
from cpk import Cpk
from dialogue import calls
from mesh import amb_records
from pack_battle import checked, compress
from pack_versus import routes, sound

ROOT=Path(__file__).resolve().parents[1]
COUNTS=(200320,94016,247040,157952)


def make(cp):
    act=read_actions(cp.read('PAC/CMN/CH/BCCMN/BCCMN.AMB'),3)
    slots=(*range(2048,2055),2060,2061,2062)
    for k in slots:
        checked(all(e.words[0]==0 for e in act[k].events(7)),k)
    total=0
    for name in cp.entries:
        if '/CMN/BG/' not in name or not name.endswith('.AMB') or '/BBCMN/' in name:
            continue
        b,=(bytes(d) for _, typ, d in amb_records(cp.read(name)) if typ==8)
        code=list(calls(b,36,len(b)))
        a2=[v for _,op,v in code if op==0xA2]
        checked(a2==[[41,0],[41,0],[43,0],[43,0],[42,7],[44,28]],(name,a2))
        motion=[v[-1] for _,op,v in code if op==0x1A and len(v)==3 and v[-1] in slots]
        checked(tuple(motion)==slots,(name,motion))
        total+=1
    checked(total==26,total)
    table=sound(cp,'SOUND/CSB/CMN/BATTLE_COMMON_SE.CSB')
    header=bytearray(struct.pack('<4sI',b'SKY1',4))
    payload=bytearray()
    for i, count in enumerate(COUNTS):
        cue=41+i
        (r,_,gain),=routes(table,cue)
        checked((r['sfreq'],r['nsmpl'],r['nch'],gain)==(44100,count,1,1000),cue)
        tag='BGSHIFT_'+('DOWN' if i>=2 else 'UP')+'_0'+str(1+i%2)
        checked(tag in r['name'],(cue,r['name']))
        raw=compress(r)
        header.extend(struct.pack('<HHI',cue,44100,len(raw)))
        payload.extend(raw)
    blob=bytes(header+payload)
    checked(len(blob)==393444,len(blob))
    print('PAL',total,'A/C scripts, 10 BSK tracks,',sum(COUNTS),'samples,',len(blob),'bytes',hashlib.sha256(blob).hexdigest())
    return blob


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)

    p.add_argument('--check',action='store_true')
    p.add_argument('--out',type=Path,default=ROOT/'build/data/sky212.nau')
    args=p.parse_args()
    data=make(Cpk(args.cpk))
    if args.check or args.out.exists():
        checked(data==args.out.read_bytes(),'Unexpected sky audio bank')
    else:
        with args.out.open('xb') as f:f.write(data)
