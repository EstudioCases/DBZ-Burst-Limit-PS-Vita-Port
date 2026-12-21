"""Stereo story effects, PAL data/scene_pan.nau, independent of BLD1."""
import argparse
import csv
import hashlib
import math
from pathlib import Path
import struct
import tempfile
import wave
import numpy as np
import drama_audio as dr
import pack_dialogue as pack
from cpk import Cpk, utf_rows

RATE, N, WIDTH = pack.RATE, pack.SAMPLES, 2 * pack.BLOCK
A = (-120, -30, 30, 120)
PAN = struct.Struct('<4sIII')
DIR = struct.Struct('<III')
REC = struct.Struct('<I')
B = math.sqrt(.5)


def stereo(node):
    """PAL 8248CF50, D158, D278 and D844-D890, relative to a centred cue.
    Fold the rear pair at -3 dB as on the existing two-channel output.
    Unchanged mono sources keep exactly their legacy level.
    """
    ao, d, v = node['p3d_ao'], node['p3d_ido']/1000, node['p3d_vo']/1000
    dry = [node['dry%d'%i]/255 for i in range(4)]
    if not ao and dry[0] == dry[1] and dry[2] == dry[3]:
        return 1., 1.
    if not (A[0] <= ao <= A[-1] and 0 <= d <= 1):
        raise ValueError(node['synname'])
    idx = next(i for i in range(3) if A[i] <= ao <= A[i+1])
    angle = math.pi*.5*(ao-A[idx])/(A[idx+1]-A[idx])
    p = [(1-d)*.5]*4
    p[idx] += math.cos(angle)*d
    p[idx+1] += math.sin(angle)*d
    left = (p[1]+B*p[0])*v + dry[0]+B*dry[2]
    right = (p[2]+B*p[3])*v + dry[1]+B*dry[3]
    normal = B*d + (1-d)*.5*(1+B)
    return left/normal, right/normal


def cues(bank):
    table = next(x['utf'] for x in utf_rows(bank) if x['name']=='SYNTH')
    syn = {x['synname']:x for x in utf_rows(table)}
    for t, cue, sound, gain in dr.cue_items(bank):
        name = cue['synth']
        for _ in range(8):
            node = syn[name]
            name = node['lnkname'].splitlines()[0]
            if name == sound['name']:
                break
        else:
            raise ValueError(cue['name'])
        yield t, cue, sound, gain, node, stereo(node)


def packet_pair(a,b):
    # Interleave two independent mono IMA WAV blocks per MS WAV stereo layout.
    a = a or bytes(pack.BLOCK)
    b = b or bytes(pack.BLOCK)
    return a[:4]+b[:4]+b''.join(a[i:i+4]+b[i:i+4] for i in range(4,pack.BLOCK,4))


def make(data, streams, lib, folder, count, scene, entries, log, out):
    if not any(l != r for *_,(l,r) in entries):
        return 0
    path = folder / 'se.csb'
    path.write_bytes(data)
    mix = np.zeros((2,count),dtype=np.int32)
    changed = np.zeros((count+N-1)//N, dtype=bool)
    end = 0
    for tick, cue, s, gain, node, (l,r) in entries:
        if s['stmflg']:
            stream, jp = streams
            e = stream.entries[s['name']]
            if e.compressed or stream.read(s['name']) != jp.read(s['name']):
                raise ValueError(('PAL streams differ', scene, cue['name']))
            src,start,n = stream.path,e.offset,e.size
        else:
            src,start,n = path,data.index(s['data']),len(s['data'])
        mono = dr.decode(lib,src,start,n,s)
        if gain != 1000:
            mono = np.sign(mono)*(np.abs(mono)*gain//1000)
        first = tick*dr.TICK
        last = first + len(mono)
        if first < 0 or last > count:
            raise ValueError((scene, cue['name'], first,last,count))
        end = max(last,end)
        if l != r:
            changed[first//N:(last+N-1)//N] = True
            log.writerow((scene, cue['id'],tick,first,len(mono),node['p3d_ao'],node['p3d_ido'],
                node['p3d_vo'],*(node['dry%d'%i] for i in range(4)),f'{l:.7f}',f'{r:.7f}',s['name']))
        # Rebuild neighbours too, so no mono residual remains under a panned hit.
        for ch, level in enumerate((l,r)):
            mix[ch,first:last] += np.rint(level*mono).astype(np.int32)
    if end != count:
        raise ValueError(('BLD1 SE sample count',scene,end,count))
    pairs=[]
    for ch in range(2):
        wav = folder / 'stereo.wav'
        with wave.open(str(wav),'wb') as w:
            w.setparams((1,2,RATE,count,'NONE','not compressed'))
            w.writeframes(np.clip(mix[ch],-32768,32767).astype('<i2').tobytes())
        pairs.append(pack.stem(wav)[1])
    saved = 0
    for idx in np.flatnonzero(changed):
        a,b = pairs[0][idx],pairs[1][idx]
        if a is None and b is None:
            continue
        out.write(REC.pack(idx))
        out.write(packet_pair(a,b))
        saved += 1
    print(scene, saved, 'stereo frames',flush=True)
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cpk',type=Path)
    parser.add_argument('--decoder',type=Path,default=dr.HERE/'palvoice.dll')
    parser.add_argument('--dialogue',type=Path,default=Path('build/data/dialogue.bin'))
    parser.add_argument('--out',type=Path,default=Path('build/data/scene_pan.nau'))
    parser.add_argument('--report',type=Path,default=Path('tests/scene_pan.tsv'))
    args = parser.parse_args()
    if args.decoder.name.lower()!='palvoice.dll':
        raise ValueError('Expected palvoice.dll')
    dr.HERE=args.decoder.resolve().parent
    with args.dialogue.open('rb') as f:
        if f.read(16) != pack.HEADER.pack(b'BLD1', RATE, 108, WIDTH//2):
            raise ValueError('BLD1 required')
        rows = [pack.ENTRY.unpack(f.read(pack.ENTRY.size)) for _ in dr.SCENES]
    cp = Cpk(args.cpk)
    streams = [Cpk(args.cpk.parent / ('STREAM_'+s+'.CPK')) for s in ('US','JP')]
    lib = dr.library()
    index=[]
    total=0
    with tempfile.TemporaryDirectory() as tmp, args.out.open('xb') as f, args.report.open('w',encoding='utf8',newline='') as t:
        writer=csv.writer(t,delimiter='\t',lineterminator='\n')
        writer.writerow(('scene','cue','tick','sample','samples','azimuth','distance','volume','dry0','dry1','dry2','dry3','left','right','element'))
        f.write(PAN.pack(b'PAN1', RATE,len(rows), WIDTH))
        f.write(bytes(DIR.size*len(rows)))
        for scene,r in zip(dr.SCENES,rows):
            code = ('SFC'.index(scene[0])+1)*100000 + int(scene[1:3])*1000 + int(scene[4:])
            if code != r[0]:
                raise ValueError(scene)
            bank=dr.sound_bank(cp.read('PAC/CMN/DR/'+scene+'.AMB'))
            entries=list(cues(bank))
            total+=len(entries)
            off=f.tell()
            n=make(bank,streams,lib,Path(tmp),r[5],scene,entries,writer,f)
            index.append((code,off,n))
        f.seek(PAN.size)
        for e in index:
            f.write(DIR.pack(*e))
    print(len(index),'scenes,',total,'SE cues,',sum(n>0 for _,_,n in index),'stereo scenes,',args.out.stat().st_size,'bytes',hashlib.sha256(args.out.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
