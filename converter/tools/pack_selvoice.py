"""Bank SUI1. Selection previews from the PAL menu. Keep the two ADX streams of cue 31."""
import argparse, csv, struct
from pathlib import Path
from pack_interface import Cpk,tables,resolve,utf_rows,checked,compress

# Instructions assigning the cue before calls to the mixer. 36 uses r5.
IMM=(0x261950,0x261b68,0x261b78,0x261984,0x261bcc,0x2636d0,0x26191c,
     0x2619b8,0x261c68,0x261c90,0x26379c,0x2619ec,0x261ce8,0x261a20,
     0x261d44,0x265034,0x2636a4)

def streams(w):
    # The source table reports 122986 samples for the reel, but the
    # actual ADX payloads declare 12032+110953. Use the decoder lengths.
    for i,part in enumerate(utf_rows(w['data'])):
        raw=part['data']
        count=struct.unpack_from('>I',raw,12)[0]
        checked(part['lpflg']==i and count>1,w['name'])
        checked(raw[:8]==bytes.fromhex('8000002403120401') and
                struct.unpack_from('>I',raw,8)[0]==44100 and
                struct.unpack_from('>H',raw,16)[0]==500,w['name'])
        data=bytearray(struct.pack('<Ihh',count,*struct.unpack_from('>hh',raw,24)))
        end=40+18*((count+31)//32)
        checked(len(raw)>=end,w['name'])
        for pos in range(40,end,18):
            step=struct.unpack_from('>H',raw,pos)[0]+1
            checked(step<=32768,w['name'])
            data.extend(struct.pack('<H',step))
            data.extend(raw[pos+2:pos+18])
        yield count,bytes(data)

def make(cpk):
    t=tables(Cpk(cpk),'MENU')
    checked(resolve(t,2)==resolve(t,46),'MENU 2/46')
    checked(resolve(t,45)[1]==resolve(t,36)[1],'MENU 36/45')
    h=bytearray(b'SUI1')
    index=bytearray(struct.pack('<I',18))
    payload=bytearray()
    report=[]
    for cue,pc in enumerate(IMM,21):
        gain,w=resolve(t,cue)
        checked(gain==(699 if cue==36 else 899),cue)
        h.extend(struct.pack('<H',gain))
        clips=list(streams(w))
        if cue==31:
            checked([n for n,_ in clips]==[12032,110953],cue)
        else:
            checked(clips==[(w['nsmpl'],compress(w))],cue)
        for part,(count,data) in enumerate(clips):
            index.extend(struct.pack('<HHI',cue,w['sfreq'],len(data)))
            payload.extend(data)
            report.append((cue,hex(0+pc),part,gain,w['name'],count,len(data)))
    return h+index+payload,report

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cpk',type=Path)

    p.add_argument('--out',type=Path,default=Path('build/data/selvoice198.nau'))
    p.add_argument('--report',type=Path,default=Path('tests/selvoice198.tsv'))
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    b,r=make(a.cpk)
    if a.check:
        checked(a.out.read_bytes()==b,a.out)
    else:
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.report.parent.mkdir(parents=True,exist_ok=True)
        with a.report.open('w',encoding='utf-8',newline='') as f:
            csv.writer(f,delimiter='\t',lineterminator='\n').writerows(
                [('cue','pal_imm','loop','gain','waveform','samples','bytes')]+r)
        tmp=a.out.with_suffix('.tmp')
        tmp.write_bytes(b)
        tmp.replace(a.out)
    print('SUI1',len(b),'bytes',len(IMM),'cues',len(r),'ADX streams')
