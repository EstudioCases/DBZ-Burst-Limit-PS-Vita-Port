"""Pack PAL stage ambience (bank 3, cue 10), preserving both AAX sections."""
from pathlib import Path
import argparse, csv, struct
from cpk import Cpk, utf_rows
from story import STAGES
from pack_interface import checked, tables


def layers(t):
    synth = {r['synname']:r for r in t['SYNTH']}
    wave = {r['name']:r for r in t['SOUND_ELEMENT']}
    top = synth[next(r['synth'] for r in t['CUE'] if r['id']==10)]
    checked((top['syntype'],top['cmplxtype'],top['pitch'],top['dlytim'])==(1,0,0,0),top['synname'])
    for link in top['lnkname'].splitlines():
        child = synth[link]
        checked((child['syntype'],child['pitch'],child['dlytim'])==(0,0,0),link)
        gain = child['volume']*top['volume']
        checked(0 < gain <= 1000000 and gain%100==0,link)
        source = wave[child['lnkname']]
        checked(not source['stmflg'] and source['nch']==1 and source['sfreq']==44100, link)
        parts = utf_rows(source['data'])
        checked([p['lpflg'] for p in parts]==[0,1],link)
        yield source['name'].rsplit('/',1)[1],gain//100,[p['data'] for p in parts]

def section(adx):
    n, = struct.unpack_from('>I',adx,12)
    end = 40+18*((n+31)//32)
    checked(0<n<=1000000 and len(adx)>=end and
            adx[:12]==bytes.fromhex('80000024 03120401 0000ac44') and
            adx[16:20]==bytes.fromhex('01f40400') and adx[34:40]==b'(c)CRI','ADX 44100 mono')
    packed = bytearray(struct.pack('<Ihh',n,*struct.unpack_from('>hh',adx,24)))
    for i in range(40,end,18):
        step = struct.unpack_from('>H',adx,i)[0]+1
        checked(step<=32768,step)
        packed.extend(struct.pack('<H',step))
        packed.extend(adx[i+2:i+18])
    return bytes(packed)

def export(cpk,out,report):
    rows,clips,mapdata = [],{},bytearray(b'ENV1')
    for stage,code in enumerate(STAGES):
        pos = stage
        node = list(layers(tables(cpk,'BACKGROUND_'+code[:-1])))
        checked(1<=len(node)<=2,code)
        for label,gain,parts in node:
            ids = [clips.setdefault(section(raw),len(clips)+1) for raw in parts]
            mapdata.extend(struct.pack('<BBH',*ids,gain))
            rows.append((stage,code,f'{pos:08X}',label,gain,*ids,
                         *(struct.unpack_from('>I',raw,12)[0] for raw in parts)))
        if len(node)==1: mapdata.extend(bytes(4))
    checked(1<=len(clips)<=128,len(clips))
    mapdata.extend(struct.pack('<I',len(clips)))
    for clip,key in clips.items():
        mapdata.extend(struct.pack('<HHI',key,44100,len(clip)))
    for clip in clips:mapdata.extend(clip)
    checked(len(mapdata)<=2097152,'Ambience size')
    for p in (out,report): p.parent.mkdir(parents=True,exist_ok=True)
    with report.open('w',encoding='utf-8',newline='') as f:
        csv.writer(f,delimiter='\t').writerows([
            ('stage','asset','pal_slot','wave','volume_x10000','intro','loop','intro_samples','loop_samples'),
            *rows])
    out.write_bytes(mapdata)
    print('ENV1:',len(STAGES),'stages,',len(rows),'layers,',len(clips),'ADX sections,',len(mapdata),'bytes')

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('cpk',type=Path)
    cli.add_argument('--out',type=Path,default=Path('build/data/ambience.nau'))
    cli.add_argument('--report',type=Path,default=Path('tests/ambience.tsv'))
    args=cli.parse_args()
    export(Cpk(args.cpk),args.out,args.report)
