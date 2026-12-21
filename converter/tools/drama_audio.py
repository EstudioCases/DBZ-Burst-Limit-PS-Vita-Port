"""Export stereo-linked PAL cutscene stems as separate signed mono 48 kHz WAVs."""
from pathlib import Path
import argparse, csv, ctypes as C, os, re, struct, sys, tempfile, wave
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from cpk import Cpk,utf_rows
RATE=48000
TICK=RATE//60
SCENES=[f'{l}{n:02d}_{t:03d}' for l,m in zip("SFC",(9,20,25)) for n in range(1,m+1) for t in (1,201)]
STEMS=('US','JP','SE')

def library():
    lib=C.CDLL(str(HERE/'palvoice.dll'))
    ptr=C.c_void_p
    lib.bl_voice_open.argtypes=[C.c_char_p,C.c_uint32,C.c_uint32]
    lib.bl_voice_open.restype=ptr
    lib.bl_voice_close.argtypes=[ptr]
    lib.bl_voice_close.restype=None
    lib.bl_voice_rate.argtypes=lib.bl_voice_samples.argtypes=[ptr]
    lib.bl_voice_mix.argtypes=[ptr,ptr,C.c_int,C.c_uint]
    return lib

def decode(lib,path,offset,size,r):
    stream=lib.bl_voice_open(os.fsencode(path),offset,size)
    if not stream:raise ValueError((path,offset,r['name']))
    try:
        hz=lib.bl_voice_rate(stream)
        n=lib.bl_voice_samples(stream)
        if r['nch']!=1 or r['sfreq']!=hz or n<=0:raise ValueError(('format',r['name'],hz,n))
        count=(n*RATE+hz-1)//hz
        pcm=np.zeros((count,2),dtype='<i2')
        if lib.bl_voice_mix(stream,pcm.ctypes.data,count,32768)!=count:raise ValueError(('decode',r['name']))
        return pcm[:,0].astype(np.int32)
    finally:
        lib.bl_voice_close(stream)

def sound_bank(amb):
    if amb[:4]!=b'#AMB':raise ValueError('AMB magic')
    n,off=struct.unpack_from('>2I',amb,16)
    out=[]
    for i in range(n):
        pos,size=struct.unpack_from('>2I',amb,off+i*16)
        if amb[pos:pos+4]==b'@UTF':
            if pos+size>len(amb):raise ValueError('AMB bounds')
            out.append(amb[pos:pos+size])
    if len(out)!=1:raise ValueError('AMB sound count')
    return out[0]

def cue_items(bank):
    rows={r['name']:utf_rows(r['utf'])for r in utf_rows(bank) if r['name'] in ('CUE','SYNTH','SOUND_ELEMENT')}
    synth={s['synname']:s for s in rows['SYNTH']}
    sounds={s['name']:s for s in rows['SOUND_ELEMENT']}
    for r in rows['CUE']:
        attr=r['udata']
        if not attr:
            if r['name'].lower().startswith('dummy'):continue
            if r['name']=='F03_001-0590':attr='0590'
            else:raise ValueError(('missing cue tick',r['name']))
        tick=int(attr.split('_',1)[0])
        node=r['synth']
        vol=1000
        for depth in range(8):
            if node in sounds:break
            s=synth[node]
            children=s['lnkname'].splitlines()
            if len(children)!=1:raise ValueError(('ambiguous synth',r['name']))
            vol=vol*s['volume']//1000
            node=children[0]
        if node not in sounds:raise ValueError(('missing sound',r['name']))
        yield tick,r,sounds[node],vol

def stem(scene,lang,bank,streams,lib,dest,scratch,details):
    clips=[]
    scratch.write_bytes(bank)
    for tick,r,s,gain in cue_items(bank):
        if tick<0 or tick>36000:raise ValueError((scene,lang,tick))
        if s['stmflg']:
            stream=streams['US' if lang=='SE' else lang]
            e=stream.entries[s['name']]
            if e.compressed:raise ValueError('compressed AAX')
            if lang=='SE':
                jp=streams['JP']
                if stream.read(s['name'])!=jp.read(s['name']):raise ValueError(('language-specific effect',s['name']))
            path,off,size=stream.path,e.offset,e.size
        else:
            path,off,size=scratch,bank.index(s['data']),len(s['data'])
        mono=decode(lib,path,off,size,s)
        if gain!=1000:
            mono=np.sign(mono)*(np.abs(mono)*gain//1000)
        clips.append((tick*TICK,mono))
        details.writerow([scene,lang,r['id'],tick,tick*TICK,len(mono),gain,r['name'],r['udata'],s['name'],s['stmflg'],s['sfreq']])
    count=max((at+len(v)for at,v in clips),default=1)
    mix=np.zeros(count,dtype=np.int32)
    for at,v in clips:mix[at:at+len(v)]+=v
    nclip=int(np.count_nonzero((mix>32767)|(mix< -32768)))
    pcm=np.clip(mix,-32768,32767).astype('<i2')
    target=dest/f'{scene}_{lang}.wav'
    with wave.open(str(target.with_suffix('.tmp')),'wb') as w:
        w.setparams((1,2,RATE,len(mix),'NONE','not compressed'))
        w.writeframes(pcm.tobytes())
    target.with_suffix('.tmp').replace(target)
    return count,nclip,len(clips)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--scene',choices=SCENES)
    args=parser.parse_args()
    base=args.root
    main=Cpk(base/'LONG2DATA_EU.CPK')
    streams={l:Cpk(base/f'STREAM_{l}.CPK') for l in STEMS[:2]}
    lib=library()
    out=HERE/'wav';out.mkdir(exist_ok=True)
    suffix='_'+args.scene if args.scene else ''
    with (HERE/f'index{suffix}.tsv').open('w',encoding='utf-8',newline='') as f,(HERE/f'events{suffix}.tsv').open('w',encoding='utf-8',newline='') as g,tempfile.TemporaryDirectory(dir=HERE) as tmp:
        index=csv.writer(f,delimiter='\t')
        details=csv.writer(g,delimiter='\t')
        index.writerow(['scene','us_samples','jp_samples','se_samples','us_clip','jp_clip','se_clip','us_cues','jp_cues','se_cues'])
        details.writerow(['scene','stem','cue','tick','sample','samples','gain1000','name','udata','element','stream','hz'])
        for scene in [args.scene] if args.scene else SCENES:
            values=[]
            for l in STEMS:
                if l=='SE':bank=sound_bank(main.read(f'PAC/CMN/DR/{scene}.AMB'))
                else:bank=main.read(f'PAC/{l}/DR/VOX/DRAMA_{scene}_VOX.CSB')
                values.append(stem(scene,l,bank,streams,lib,out,Path(tmp)/'bank.csb',details))
            row=[scene]+[a for col in zip(*values)for a in col]
            index.writerow(row)
            f.flush();g.flush()
            print(*row,flush=True)
if __name__=='__main__':main()
