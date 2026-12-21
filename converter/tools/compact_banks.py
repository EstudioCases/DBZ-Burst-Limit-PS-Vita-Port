"""Convert old BVG3/4 to BVG5. Keep all static data and replace only pose streams."""
from pathlib import Path
import argparse, csv, struct, tempfile, hashlib
import numpy as np
from numba import njit
import bake
from posebank import HEADER, MAP, LOGICAL, NONE, validate_table
from share_poses import PAIRS

BIND=np.dtype([('pos','<f4',3),('norm','<f4',3),('weights','<f4',4),('joints','<u2',4)])
ROOT=Path(__file__).resolve().parents[1]
def check(ok,why):
    if not ok: raise ValueError(why)
def get(f,fmt):
    return struct.unpack(fmt,f.read(struct.calcsize(fmt)))

def read_bvg(data,name):
    src=data/(name+'.bvg')
    with src.open('rb') as f:
        h=HEADER.unpack(f.read(HEADER.size))
        magic,nv,ni,nf,w,hgt,rw,rh=h
        check(magic in (b'BVG3',b'BVG4') and 0<nv<=10000 and 0<ni<524288 and ni%3==0,src)
        check(w==hgt==2048 and rw*rh<=262144,src)
        table=MAP.unpack(f.read(MAP.size))
        validate_table(table,nf)
        n=HEADER.size+MAP.size+w*hgt+4*rw*rh
        off=n+ni*2+nv*12
        size=src.stat().st_size
        check(size==off+(nf*nv*12 if magic==b'BVG3' else 0),src)
        f.seek(0)
        prefix=f.read(off)
        idx=np.frombuffer(prefix,'<u2',ni,n)
        check(idx.max()<nv,src)
    if magic==b'BVG4':
        donor=data/(PAIRS[name]+'.bvg')
        with donor.open('rb') as f:
            tag,v,i,count,x,y,r,s=HEADER.unpack(f.read(HEADER.size))
            check((tag,v,i,count)==(b'BVG3',nv,ni,nf) and table==MAP.unpack(f.read(MAP.size)),donor)
            f.seek(x*y+r*s*4,1)
            check(f.read(2*ni)==idx.tobytes(),donor)
            pose=f.tell()+nv*12
            check(donor.stat().st_size==pose+nv*nf*12,donor)
    else:
        donor=src;pose=off
    return prefix,table,idx,np.memmap(donor,mode='r',dtype='<f2',offset=pose,shape=(nf,nv,6))

def blm_bytes(args,name,actor,code):
    folder=args.forms if code else args.base
    if folder and (folder/(name+'.blm')).is_file():
        return (folder/(name+'.blm')).read_bytes()
    check(args.archive,'Missing BLM1 for '+name+' and --archive not set')
    from cpk import Cpk
    from forms import FormCPK
    import pack_fighters as pf
    c=Cpk(args.archive)
    if code:c=FormCPK(c,actor,code)
    raw=c.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    with tempfile.TemporaryDirectory(dir=args.out) as temp:
        file=Path(temp)/(name+'.blm')
        pf.build(c,actor,(pf.read_actions(raw,3),pf.MotionBank(raw,11)),file)
        return file.read_bytes()

def remap(name,raw,idx,amv,nj):
    _,_,groups,poses,_=bake.parse(memoryview(raw))
    skin=np.concatenate([g for _,g,_ in groups])
    check(len(poses)==LOGICAL and len(amv)-len(skin) in (0,4),name)
    indices=[];offset=0
    for header,g,tri in groups:
        indices.append(tri.astype('i4')+offset)
        offset+=len(g)
    orig=np.concatenate(indices)
    mapping=np.arange(len(amv))
    mapping[idx]=orig
    check(np.array_equal(mapping[idx],orig) and mapping.max()<len(skin),name)
    skin=skin[mapping]
    # The order in drama_motion.mesh / combo_motion.make_model is ascending
    # original skeleton index, restricted to nonzero influences. Validate the
    # exact byte representation of all 48 * nv bytes before using that order.
    used=np.unique(skin['joints'][skin['weights']!=0])
    check(len(used)==nj and nj<=192,(name,len(used),nj))
    lut=np.zeros(poses.shape[1],'<u2')
    lut[used]=np.arange(nj)
    s=np.empty(len(skin),BIND)
    s['pos']=skin['bind'][:,:3]
    s['norm']=skin['bind'][:,3:6]
    s['joints']=lut[skin['joints']]
    s['weights']=skin['weights']
    check(s.tobytes()==amv.tobytes(),('Bind mismatch',name))
    return np.ascontiguousarray(poses[:,used].transpose(0,1,3,2),'<f4')

@njit(cache=False,fastmath=False)
def evaluate(bind,m):
    """Replicate both bake.pose_frames and skin_into (nonfused VMLA.f32)."""
    original=np.zeros((len(m),len(bind),6),np.float32)
    runtime=np.zeros((len(m),len(bind),3),np.float32)
    zero=np.float32(0)
    for frame in range(len(m)):
        for i in range(len(bind)):
            p=bind[i].pos;n=bind[i].norm
            for k in range(4):
                w=bind[i].weights[k]
                if w==zero:continue
                q=m[frame,bind[i].joints[k]]
                for j in range(3):
                    a=q[0,j]*p[0];b=q[1,j]*p[1];c=q[2,j]*p[2];t=q[3,j]
                    original[frame,i,j]+=(((a+b)+c)+t)*w
                    original[frame,i,j+3]+=((q[0,j]*n[0]+q[1,j]*n[1])+q[2,j]*n[2])*w
                    runtime[frame,i,j]+=(((t+a)+b)+c)*w
    return original,runtime

def verify(blm,bind,table,orig,packed):
    # First-use order. A compressed physical pose may stand for several
    # logical frames whose matrices are different below half precision.
    repeats=set();changed=0;worst=0.;drift=0.;quant=0.;normal=0.;bad=0;alt=0
    for k,i in enumerate(table):
        if i!=NONE and not np.array_equal(blm[k],packed[i]):repeats.add(k)
    for off in range(0,len(orig),24):
        ref=orig[off:off+24]
        xyz,rt=evaluate(bind,packed[off:off+24])
        f16=xyz.astype('<f2')
        bad+=int(np.count_nonzero(f16.view('<u2')!=ref.view('<u2')))
        changed+=int(np.count_nonzero(rt.astype('<f2').view('<u2')!=ref[:,:,:3].view('<u2')))
        worst=max(worst,float(np.max(np.abs(rt-ref[:,:,:3]))))
        drift=max(drift,float(np.max(np.abs(rt-xyz[:,:,:3]))))
        quant=max(quant,float(np.max(np.abs(xyz[:,:,:3]-ref[:,:,:3]))))
        normal=max(normal,float(np.max(np.abs(xyz[:,:,3:]-ref[:,:,3:]))))
    for k in sorted(repeats):
        xyz,_=evaluate(bind,blm[k:k+1])
        alt+=int(np.count_nonzero(xyz[0].astype('<f2').view('<u2')!=orig[table[k]].view('<u2')))
    check(bad==alt==0 and drift<.0001 and worst<=quant+.0001 and normal<.002,
          ('Control failed',bad,alt,drift,worst,normal))
    return len(repeats),bad,changed,worst,drift,quant,normal

def convert(args,row,amvfile,offs):
    mid,aid,form=map(int,(row['model'],row['actor'],row['code']))
    name=f'form{aid}_{form}' if form else f'fighter{aid}'
    prefix,table,idx,orig=read_bvg(args.data,name)
    nf,nv,_=orig.shape
    amvfile.seek(offs[mid]);id,v,nj,_,_,_=get(amvfile,'<6I')
    check(id==mid and v==nv and 0<nj<=192,(name,'combo header'))
    bind=np.frombuffer(amvfile.read(48*nv),BIND)
    blm=remap(name,blm_bytes(args,name,row['name'],form),idx,bind,nj)
    first=[table.index(i) for i in range(nf)]
    poses=blm[first]
    check(poses.shape==(nf,nj,4,3) and np.isfinite(poses).all(),name)
    out=args.out/(name+'.bvg')
    stage=out.with_suffix('.tmp')
    with stage.open('wb') as f:
        f.write(b'BVG5');f.write(prefix[4:]);f.write(poses.tobytes())
    blob=stage.read_bytes()
    check(blob[:4]==b'BVG5' and blob[4:len(prefix)]==prefix[4:] and len(blob)==len(prefix)+nf*nj*48,name)
    saved=np.frombuffer(blob,'<f4',offset=len(prefix)).reshape(nf,nj,4,3)
    check(np.array_equal(poses,saved),name)
    results=verify(blm,bind,table,orig,saved)
    stage.replace(out)
    old=(args.data/out.name).stat().st_size
    return mid,name,prefix[:4].decode(),nv,nj,nf,len(prefix),old,len(blob),nf*nj*48,*results,hashlib.sha256(blob).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',type=Path,default=ROOT/'build/data')
    p.add_argument('--models',type=Path,default=ROOT/'tests/models.tsv')
    p.add_argument('--base',type=Path)
    p.add_argument('--forms',type=Path)
    p.add_argument('--archive',type=Path)
    p.add_argument('--out',type=Path,default=ROOT/'build/bvg5')
    p.add_argument('--report',type=Path,default=ROOT/'tests/banks.tsv')
    p.add_argument('--only',nargs='+',type=int)
    args=p.parse_args()
    check(args.data.resolve()!=args.out.resolve(),'Choose another output')
    args.out.mkdir(parents=True,exist_ok=True)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    with args.models.open(encoding='ascii') as f: rows=list(csv.DictReader(f,delimiter='\t'))
    check([int(r['model']) for r in rows]==list(range(58)),args.models)
    with (args.data/'combos.amv').open('rb') as src,args.report.open('w',newline='',encoding='ascii') as rep:
        check(get(src,'<4sI')==(b'AMV1',58),'AMV header')
        offsets=get(src,'<58I')
        writer=csv.writer(rep,delimiter='\t')
        writer.writerow('model name ref nv nj nf prefix old_bytes new_bytes matrix_bytes duplicate_palette old_half_errors translation_first_half_diff max_xyz_from_half max_xyz_fp32_drift max_old_xyz_quant max_normal_from_half sha256'.split())
        for row in rows:
            if args.only and int(row['model']) not in args.only:continue
            rec=convert(args,row,src,offsets)
            writer.writerow(rec);rep.flush()
            print(*rec[:-1],flush=True)

if __name__=='__main__':main()
