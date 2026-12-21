"""SPX 50. Pack the PAL UMA scenes from the CSB plus the two AAX archives."""
from pathlib import Path
import argparse, hashlib, struct
from cpk import Cpk
from dialogue import calls
from mesh import amb_records
from pack_battle import checked
from pack_nat_audio import fighters
from pack_versus import sound, routes, pack_raw

ROOT = Path(__file__).resolve().parents[1]
VOICES = (77,79,81,82,83,84,85)
SAMPLES = (209152,242688,242688,242688,242688,242688,103680,253184,207360)

def chunk(table, stream=None, actor='', lang=''):
    keys = VOICES if actor else range(110,119)
    rows, data = [], bytearray()
    for cue in keys:
        choices = list(routes(table,cue))
        split = actor in ('GOK','GHM','FRZ','CEL') and (lang,actor)!=('JP','CEL') and cue in (77,79,85)
        checked(len(choices)==1+split,(actor,lang,cue))
        for index,(record,route,gain) in enumerate(choices):
            name = record['name']
            checked((record['nch'],record['sfreq'],gain)==(1,22050 if actor else 44100,800 if lang=='JP' else 1000), name)
            if split: checked(('_M%d_'%(index+1)) in name,name)
            if not actor:
                checked('UMA_SE' in name and record['nsmpl']==SAMPLES[cue-110],name)
            raw = pack_raw(record,stream)
            rows.append((cue,record['sfreq'],len(raw)))
            data.extend(raw)
    return struct.pack('<I',len(rows))+b''.join(struct.pack('<HHI',*r) for r in rows)+data

def make(cp, folder):
    stream = {lang:Cpk(folder/f'STREAM_{lang}.CPK') for lang in ('US','JP')}
    common = sound(cp,'SOUND/CSB/CMN/BATTLE_COMMON_SE.CSB')
    banks = [chunk(common)]
    for actor in fighters:
        local = cp.read(f'PAC/CMN/CH/BC{actor}/BC{actor}M0.AMB')
        script, = (bytes(b) for _,_,b in amb_records(local) if bytes(b[:4])==b'#SPX')
        base = struct.unpack_from('>I',script,20)[0]
        stub = base+struct.unpack_from('>I',script,32+4*50)[0]
        start = base+struct.unpack_from('<I',script,stub+2)[0]
        code = list(calls(script,start,start+0x28fd))
        checked([a for _,o,a in code if o==0xa2]==[[110,5],[0],[118,0],[116,0],[117,0]],actor)
        checked([a for _,o,a in code if o==0xbe]==[[77],[79],[79],[85]],actor)
        checked([a for _,o,a in code if o==0xbf]==[[1],[2],[0],[3]],actor)
        checked([a for _,o,a in code if o==0xa0]==[[0,84,0],[0,81,0],[0,81,5],[0,82,15],[0,82,5],[0,83,90]],actor)
        checked([script[start+p] for p in (0xa87,0xab7,0xac8,0xaf8,0xb28,0xb39)]==[111,112,114,111,113,115],actor)
        for lang in ('US','JP'):
            banks.append(chunk(sound(cp,f'SOUND/CSB/{lang}/BATTLE_{actor}_VOX.CSB'),stream[lang],actor,lang))
    blob = struct.pack('<4s43I',b'UMA1',*map(len,banks))+b''.join(banks)
    print('UMA1 bytes',len(blob),'clips',sum(struct.unpack_from('<I',b)[0] for b in banks),
          'shared',len(banks[0]),'max voices per actor',max(map(len,banks[1:])),hashlib.sha256(blob).hexdigest())
    return blob

if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('streams',type=Path)
    p.add_argument('--check',action='store_true')
    p.add_argument('--out',type=Path,default=ROOT/'build/data/contest213.nau')
    a = p.parse_args()
    data = make(Cpk(a.cpk),a.streams)
    if a.check or a.out.exists():
        checked(data==a.out.read_bytes(),'Unexpected contest audio bank')
    else:
        with a.out.open('xb') as f:f.write(data)
