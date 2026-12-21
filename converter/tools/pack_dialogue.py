"""Build the native PAL Z Chronicles voice bank for Vita."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import struct
import subprocess
import wave

ROOT=Path(__file__).resolve().parents[1]
HEADER=struct.Struct('<4s3I')
ENTRY=struct.Struct('<6I')
RATE=48000
BLOCK=512
SAMPLES=1017
COUNT=108
LANES=('US','JP','SE')


def scenes(story):
    with story.open(encoding='utf-8-sig', newline='') as f:
        rows=list(csv.DictReader(f, delimiter='\t'))
    if len(rows)*2!=COUNT:
        raise ValueError(f'Expected {COUNT//2} PAL episodes')
    entries=[]
    for i,r in enumerate(rows):
        if int(r['chapter'])!=i+1:
            raise ValueError(f'Unexpected PAL episode {i+1}')
        for field in ('intro_id','ending_id'):
            spx=int(r[field])
            arc,num=divmod(spx,100000)
            seq,version=divmod(num,1000)
            if arc not in (1,2,3) or seq<1 or version not in (1,201):
                raise ValueError(f'Not a story SPX {spx}')
            entries.append((spx,f'{"SFC"[arc-1]}{seq:02}_{version:03}'))
    if len(set(entries))!=COUNT:
        raise ValueError('Duplicate SPX')
    return entries


def stem(path):
    with wave.open(str(path),'rb') as f:
        n=f.getnframes()
        if (f.getnchannels(),f.getsampwidth(),f.getframerate(),f.getcomptype())!=(1,2,RATE,'NONE') or not 1<=n<=600*RATE:
            raise ValueError(f'Expected 48 kHz mono PCM16LE in {path}')
        raw=f.readframes(n)
    if len(raw)!=2*n:
        raise ValueError(f'Truncated PCM {path}')
    count=(n+SAMPLES-1)//SAMPLES
    # Sparse packets never seek over silence. A missing block is decoded as zero.
    silent=[not raw[i:i+2*SAMPLES].strip(b'\0') for i in range(0,len(raw),2*SAMPLES)]
    if all(silent):
        return n,[None]*count
    encoded=subprocess.run(['ffmpeg','-nostdin','-v','error','-f','s16le','-ar',str(RATE),
        '-ac','1','-i','pipe:0','-c:a','adpcm_ima_wav','-block_size',str(BLOCK),'-f','wav','pipe:1'],
        input=raw,stdout=subprocess.PIPE,check=True).stdout
    off=12
    fmt=False
    while off+8<=len(encoded):
        tag,length=struct.unpack_from('<4sI',encoded,off)
        off+=8
        if tag==b'fmt ' and length>=20:
            code,ch,hz,_,sz,bits,_,ns=struct.unpack_from('<HHIIHHHH',encoded,off)
            fmt=(code,ch,hz,sz,bits,ns)==(17,1,RATE,BLOCK,4,SAMPLES)
        if tag==b'data':
            if not fmt or len(encoded)-off!=BLOCK*count or length not in (BLOCK*count,0xffffffff):
                raise ValueError(f'Unexpected IMA header or sample count in {path}')
            packets=[]
            for j in range(count):
                pos=off+j*BLOCK
                if encoded[pos+2]>88 or encoded[pos+3]:
                    raise ValueError(f'Invalid ADPCM index in {path}')
                packets.append(None if silent[j] else encoded[pos:pos+BLOCK])
            return n,packets
        off+=length+(length&1)
    raise ValueError('No FFmpeg data chunk')


def encode(directory,name,pool):
    parts=list(pool.map(stem,[directory/f'{name}_{lane}.wav' for lane in LANES]))
    raw=bytearray()
    for b in range(max(len(p) for _,p in parts)):
        k=len(raw)
        raw.append(0)
        for i,(_,packets) in enumerate(parts):
            if b<len(packets) and packets[b] is not None:
                raw[k]|=1<<i
                raw+=packets[b]
    return [n for n,_ in parts],raw


def pack(directory,story,dst,workers):
    records=scenes(story)
    for _,name in records:
        for lane in LANES:
            p=directory/f'{name}_{lane}.wav'
            if not p.is_file():
                raise FileNotFoundError(p)
    dst.parent.mkdir(parents=True,exist_ok=True)
    tmp=dst.with_suffix(dst.suffix+'.tmp')
    pcm=0
    table=bytearray()
    with tmp.open('wb') as out, ThreadPoolExecutor(max_workers=workers) as pool:
        out.write(HEADER.pack(b'BLD1',RATE,COUNT,BLOCK))
        out.write(bytes(COUNT*ENTRY.size))
        for index,(spx,name) in enumerate(records):
            lengths,data=encode(directory,name,pool)
            pcm+=2*sum(lengths)
            table+=ENTRY.pack(spx,out.tell(),len(data),*lengths)
            out.write(data)
            print(index,name,*lengths,len(data),flush=True)
        if out.tell()>0x7fffffff:
            raise ValueError('Bank exceeds 32-bit file range')
        out.seek(HEADER.size)
        out.write(table)
    tmp.replace(dst)
    print(f'{COUNT} scenes, {pcm} PCM bytes, {dst.stat().st_size} BLD1 bytes, {dst}')


if __name__=='__main__':
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('wav',type=Path)
    arg.add_argument('--story',type=Path,default=ROOT/'tests/story.tsv')
    arg.add_argument('--out',type=Path,default=ROOT/'build/data/dialogue.bin')
    arg.add_argument('--workers',type=int,choices=(1,2,3),default=3)
    args=arg.parse_args()
    pack(args.wav,args.story,args.out,args.workers)
