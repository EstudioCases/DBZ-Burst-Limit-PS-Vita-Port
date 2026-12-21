"""Preserve original X/Z joint coordinates together with the Y samples already"""
import argparse, csv, struct, hashlib
import numpy as np
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def check(ok,why):
    if not ok: raise ValueError(why)
def digest(data):
    return hashlib.sha256(data).digest()
def validate(xz,xy,tag):
    check(xz.shape==xy.shape and np.isfinite(xz).all(),tag)
    err=np.max(abs(xz[...,0]*np.float32(.365)+xz[...,1]*np.float32(.931)-xy[...,0]))
    check(err<.00015,(tag,err))
    return err
def directory(stream):
    stream.seek(0)
    return struct.unpack('<4s60I',stream.read(244))[2:]
def pack(basic,amv,base):
    data=base/'build/data'
    paths=['basic','basic_air']
    joint=np.memmap(data/'bl_body_joints.f32',dtype='<f4',mode='r',shape=(58,376,15,3))
    ground=[np.memmap(basic/(n+'.xz'),mode='r',dtype='<f4').reshape(-1,15,2) for n in paths]
    roots=[np.memmap(basic/(n+'.root'),mode='r',dtype='<f4',offset=244).reshape(-1,3) for n in paths]
    cursor=[0,0]
    with (data/'scope.spt').open('wb') as out,(data/'combos.amv').open('rb') as motions,(data/'bl_motion_joints.bin').open('rb') as hits,(data/'basic.bmv').open('rb') as g,(data/'basic_air.bmv').open('rb') as h,(base/'tests/space.tsv').open('w',encoding='utf8',newline='') as report:
        sheet=csv.writer(report,delimiter='\t',lineterminator='\n')
        sheet.writerow('model poses actions samples windows ground air maxProjectionError'.split())
        mot=struct.unpack('<4s59I',motions.read(240))[2:]+((data/'combos.amv').stat().st_size,)
        hit=directory(hits)
        dirs=[directory(f) for f in (g,h)]
        out.write(bytes(244))
        offsets=[244]
        for i in range(58):
            motions.seek(mot[i]);raw=motions.read(mot[i+1]-mot[i])
            mi,nv,nj,nm,ns,npal=struct.unpack_from('<6I',raw)
            other=(amv/f'{i}.moves').read_bytes()
            check(mi==i and len(raw)==len(other),(i,'AMV layout'))
            check(raw[:24+48*nv+16*nm]==other[:24+48*nv+16*nm],(i,'palette'))
            check(raw[-20*ns:]==other[-20*ns:],(i,'actions'))
            xz=(amv/f'{i}.xz').read_bytes()
            check(len(xz)==npal*120+ns*12,(i,len(xz)))
            hits.seek(hit[i]);xy=np.frombuffer(hits.read(hit[i+1]-hit[i]),'<f4').reshape(-1,15,2)
            joints=np.frombuffer(xz,'<f4',count=30*npal).reshape(-1,15,2)
            err=validate(joints,xy,('AMV',i))
            action=np.frombuffer(xz,'<f4',offset=120*npal).reshape(-1,3)
            keys=np.frombuffer(raw[-20*ns:],dtype=[('step','f'),('xy','f',2),('radius','f'),('damage','H'),('hit','B'),('joint','B')])
            err=max(err,validate(action[:,:2],keys['xy'],('AMV action',i)))
            sizes=[];blocks=[];delta=[]
            for b,bank in enumerate((g,h)):
                bank.seek(dirs[b][i])
                model,njoint,n,count=struct.unpack('<4I',bank.read(16))
                check(model==i and njoint==nj,(b,i))
                cues=list(struct.iter_unpack('<4I',bank.read(n*16)))
                xy=np.frombuffer(bank.read(count*120),'<f4').reshape(-1,15,2)
                offset=cursor[b];cursor[b]+=count
                pos=ground[b][offset:offset+count]
                err=max(err,validate(pos,xy,(b,i)))
                blocks.append(pos);sizes.append(count)
                steps=np.zeros((count,2),dtype='<f4')
                step=np.diff(roots[b][offset:offset+count],axis=0)
                steps[1:]=step[:,(0,2)]
                for _,_,first,duration in cues:steps[first]=0
                delta.append(steps)
            out.write(struct.pack('<5I',i,npal,ns,*sizes))
            joint[i][:,:,(0,2)].tofile(out)
            out.write(xz[:120*npal])
            for z in blocks:z.tofile(out)
            out.write(xz[120*npal:])
            for r in delta:r.tofile(out)
            offsets.append(out.tell())
            sheet.writerow([i,npal,nm,ns,int(np.count_nonzero(keys['hit'])),*sizes,float(err)])
            print(i,ns,npal,*sizes,err,flush=True)
        for k in range(2):check(len(ground[k])==len(roots[k])==cursor[k],('coverage',k))
        out.seek(0);out.write(struct.pack('<4s60I',b'SPT1',58,*offsets))
        print('SPT1',offsets[-1],sum(cursor))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('basic',type=Path);p.add_argument('strikes',type=Path)
    opt=p.parse_args()
    pack(opt.basic,opt.strikes,ROOT)
