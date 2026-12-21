"""Store the PAL basic-action palettes and their exact collision centers."""
from pathlib import Path
import numpy as np
import struct, argparse, csv
ROOT=Path(__file__).resolve().parents[1]
def require(test,caption):
    if not test:raise ValueError(caption)
def scales(a,maximum):
    high=np.max(np.abs(a),axis=(1,2,3))
    require(np.isfinite(high).all(),'invalid coefficient')
    # One bit below overflow, with the full symmetric range at scale 1.
    bits=np.maximum(0,np.ceil(np.log2(np.maximum(1.,high)))).astype('i4')
    require(np.max(bits)<=maximum,'palette range')
    factor=np.ldexp(np.full(len(bits),32767,dtype='f4'),-bits)
    return bits, factor[:,None,None,None]
def compress(p,nj,model,bank,limit):
    count=len(p);stride=8+12*nj
    data=np.zeros(((count+7)//8)*8,dtype=p.dtype)
    data[:count]=p
    mats=data['mat'].reshape(-1,8,nj,12)
    out=np.empty((len(data),stride),'<u2')
    rot,trans=mats[:,:,:,:9],mats[:,:,:,9:]
    rb,rs=scales(rot,8)
    tb,ts=scales(trans,16)
    q=out[:,8:].view('<i2').reshape(len(mats),8,nj,12)
    q[:,:,:,:9]=np.rint(rot*rs)
    q[:,:,:,9:]=np.rint(trans*ts)
    dr=float(np.abs(q[:,:,:,:9]/rs-rot).max())
    dt=float(np.abs(q[:,:,:,9:]/ts-trans).max())
    bound=limit*dr+dt
    require(dr<.000125 and dt<.008 and bound<.01,(model,bank,limit,dr,dt,bound))
    flags=(rb<<8)|(tb<<16)
    out[:,:8].view('<f4')[:,:3]=data['root']
    require(data['face'].max()<=8,'expression')
    out[:,:8].view('<u4')[:,3]=data['face'] | flags.repeat(8).astype('<u4')
    delta=q.copy()
    delta[:,1:]=np.diff(q,axis=1)
    require(np.array_equal(np.cumsum(delta,axis=1,dtype='<i2'),q),'delta')
    q[:]=delta
    return out[:count].tobytes(),(dr,dt,bound)
def convert(root,src,dest,report):
    result=[]
    dest.mkdir(parents=True,exist_ok=True)
    with (root/'build/data/combos.amv').open('rb') as amv:
        sig,models,*moves=struct.unpack('<4s59I',amv.read(240))
        require((sig,models)==(b'AMV1',58),'combos')
        for bank,stem in enumerate(('basic','basic_air')):
            target=dest/(stem+'.bmv')
            with (src/(stem+'.amv')).open('rb') as f,(src/(stem+'.jnt')).open('rb') as centres,target.open('wb') as fp:
                tag,total,*offsets=struct.unpack('<4s59I',f.read(240))
                header,parts,*spans=struct.unpack('<4s60I',centres.read(244))
                require((tag,total,header,parts)==(b'APV1',58,b'JNT1',58),'input')
                offsets.append(f.seek(0,2))
                fp.write(bytes(244))
                starts=[244]
                for i in range(58):
                    f.seek(offsets[i])
                    h=f.read(16)
                    model,nj,n,npal=struct.unpack('<4I',h)
                    require(model==i and 0<nj<=192 and 0<n<=192 and 0<npal<=8192,model)
                    fp.write(h)
                    cues=f.read(n*16)
                    entries=np.frombuffer(cues,'<u4').reshape(n,4)
                    require(np.all(entries[1:,0]>entries[:-1,0]) and (entries[:,3]>0).all() and
                          np.max(entries[:,2]+entries[:,3])<=npal and np.max(entries[:,0])<1024,('cue',model))
                    fp.write(cues)
                    require(spans[i+1]-spans[i]==npal*120,'JNT1')
                    centres.seek(spans[i])
                    points=centres.read(npal*120)
                    require(len(points)==npal*120 and np.isfinite(np.frombuffer(points,'<f4')).all(),'center')
                    fp.write(points)
                    amv.seek(moves[i])
                    mod,nv,joints=struct.unpack('<3I',amv.read(12))
                    require((mod,joints)==(model,nj),'bones')
                    amv.read(12)
                    vertices=np.frombuffer(amv.read(nv*48),'<f4').reshape(-1,12)
                    longest=float(np.abs(vertices[:,:3]).sum(axis=1).max())
                    dtype=np.dtype([('root','<f4',3),('face','<u4'),('mat','<f4',(nj,4,3))])
                    p=np.fromfile(f,dtype,npal)
                    require(f.tell()==offsets[i+1] and len(p)==npal,'length')
                    buf,errors=compress(p,nj,i,stem,longest)
                    fp.write(buf)
                    starts.append(fp.tell())
                    require(starts[-1]<2**31,'seek')
                    result.append((stem,i,nj,n,npal,len(buf),*errors))
                    print(stem,i,n,npal,starts[-1],*errors,flush=True)
                fp.seek(0)
                fp.write(struct.pack('<4s60I',b'BMV1',58,*starts))
    report.parent.mkdir(parents=True,exist_ok=True)
    with report.open('w',encoding='utf8',newline='') as f:
        writer=csv.writer(f,delimiter='\t',lineterminator='\n')
        writer.writerow('bank model joints slots poses bytes maxRotationError maxTranslationError maxCoordinateErrorBound'.split())
        writer.writerows(result)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('--base',type=Path,default=ROOT)
    parser.add_argument('--out',type=Path,default=ROOT/'build/data')
    parser.add_argument('--report',type=Path,default=ROOT/'tests/basic_precision.tsv')
    args=parser.parse_args()
    convert(args.base,args.source,args.out,args.report)
