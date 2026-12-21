"""Pack additional offline card voices/effects as independent sparse IMA lanes."""
import argparse, csv, io, os, struct, tempfile, wave, hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from ld_dialogue219 import plan,takes_info,ROOT,Raw
import drama_audio as da
import pack_dialogue as pd
from pack_versus import sound,routes

def voice(c,lib,streams,dir,key,v,lang,items,gc,tab):
    name=f'PAC/{lang}/DR/VOX/'+('GC/' if gc else '')+f'DRAMA_{v}_VOX.CSB'
    bank=sound(c,name);raw=c.read(name)
    scratch=dir/'voice.csb'
    scratch.write_bytes(raw)
    clips=[]
    for i,t,role in items:
        (s,_,vol),=routes(bank,i)
        if s['stmflg']:
            f=streams[lang];e=f.entries[s['name']]
            assert not e.compressed
            source,off,size=f.path,e.offset,e.size
        else:
            source,off,size=scratch,raw.index(s['data']),len(s['data'])
        mono=da.decode(lib,source,off,size,s)
        if vol!=1000:mono=np.sign(mono)*(np.abs(mono)*vol//1000)
        clips.append((t*da.TICK,mono))
        tab.writerow((key,lang,i,t,t*da.TICK,len(mono),vol,v,role,s['name'],s['stmflg'],s['sfreq']))
    n=max(at+len(x) for at,x in clips)
    out=np.zeros(n,dtype=np.int32)
    for at,x in clips:out[at:at+len(x)]+=x
    target=dir/'speech.wav'
    with wave.open(str(target),'wb') as f:
        f.setparams((1,2,da.RATE,len(out),'NONE','not compressed'))
        f.writeframes(np.clip(out,-32768,32767).astype('<i2').tobytes())
    return lane(target)

def lane(p):
    length,packets=pd.stem(p)
    raw=bytearray()
    for b in packets:
        raw.append(int(bool(b)))
        if b:raw.extend(b)
    return length,bytes(raw)

def build(c,img,lib,streamdir,root,path):
    _,_,effects,takes=plan(c,img)
    info=list(takes_info(c,takes))
    streams={k:da.Cpk(streamdir/f'STREAM_{k}.CPK')for k in ('US','JP')}
    def task(j):
        with tempfile.TemporaryDirectory(dir=root) as ts:
            dest=Path(ts);report=io.StringIO()
            tab=csv.writer(report,delimiter='\t',lineterminator='\n')
            if j<2*len(takes):
                i=j//2;key,v,sub,r= takes[i]
                length,raw=voice(c,lib,streams,dest,key,v,('US','JP')[j%2],info[i][2],bool(r),tab)
            else:
                code,key,*_=effects[j-2*len(takes)]
                buf=da.sound_bank(c.read(f'PAC/CMN/DR/{key}.AMB'))
                da.stem(key,'SE',buf,streams,lib,dest,dest/'se.csb',tab)
                length,raw=lane(dest/(key+'_SE.wav'))
            return length,raw,report.getvalue()
    count=2*len(takes)+len(effects)
    with path.open('wb') as f,ThreadPoolExecutor(4) as pool:
        f.write(struct.pack('<4s3I',b'LDV1',da.RATE,count,pd.BLOCK))
        f.write(bytes(12*count));directory=[];cache={};size=0
        lines=['key\tlanguage\tid\ttick\tstart\tsamples\tgain\tname\tactor_or_udata\twave\tstream\thz\n']
        for j,(n,data,body) in enumerate(pool.map(task,range(count))):
            assert 0<n<=60*da.RATE
            tag=hashlib.sha256(data).digest()
            if tag not in cache:
                cache[tag]=f.tell()
                f.write(data)
            directory.append(struct.pack('<3I',cache[tag],len(data),n))
            size+=len(data);lines.append(body)
            if j%100==99:print('lane',j+1,f.tell(),flush=True)
        end=f.tell()
        f.seek(16);f.write(b''.join(directory))
    print('LDV1 streams',count,'unique',len(cache),'size',end,'shared',size+16+12*count-end)
    return ''.join(lines)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('cpk',type=Path)
    p.add_argument('--cache',type=Path);p.add_argument('--dll',type=Path,required=True)
    p.add_argument('--streams',type=Path,required=True)
    p.add_argument('--out',type=Path,default=ROOT/'build/pieces/carddub219.nau')
    p.add_argument('--report',type=Path,default=ROOT/'tests/carddub219.tsv')
    p.add_argument('--check',action='store_true')
    a=p.parse_args();da.HERE=a.dll.resolve()
    c=Raw(a.cpk,a.cache)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as tmp:
        tmp=Path(tmp);path=tmp/'dub.tmp'
        text=build(c,None,da.library(),a.streams,tmp,path)
        if a.check:
            assert text==a.report.read_text('utf8') and path.read_bytes()==a.out.read_bytes()
        else:
            os.replace(path,a.out)
            a.report.write_text(text,'utf8',newline='\n')
if __name__=='__main__':main()
