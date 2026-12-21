"""Build PAL alternate bodies and attachment samples with unchanged action banks."""
from pathlib import Path
import os, argparse, contextlib, time, traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
for key in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):
    os.environ[key]='1'
import numpy as np
from cpk import Cpk
import pack_fighters as pf
import batch, ubc_actor, posebank

FORMS = tuple((index, variant) for index in (0,1,3,10,11,12)
              for variant in range(1,5 if index==11 else 3))
WARDROBE = ((0,22),(0,30),(1,20),(1,21),(1,22),(11,20),(12,22),(13,20),
            (5,20),(3,21),(3,22),(0,20),(0,21),(0,31),(0,32),(3,20),
            (12,20),(12,21),(13,30),(11,21),(11,22),(11,23),(11,24))
ROOT = Path(__file__).resolve().parents[1]
class FormCPK:
    def __init__(self,src,actor,form):
        self.src=src
        stem=f'PAC/CMN/CH/{actor}/{actor}'
        self.map={stem+'000.'+ext:stem+f'{form:03d}.'+ext for ext in ('AMB','NUX')}
        if not self.map.values() or any(v not in src.entries for v in self.map.values()):
            raise ValueError(f'No PAL files for {actor} {form}')
    def read(self,name):
        return self.src.read(self.map.get(name,name))

def sizes(bvg):
    _,nv,_,nf,*_=posebank.validate_file(bvg)
    posed=np.memmap(bvg,dtype='<f2',mode='r',offset=bvg.stat().st_size-12*nv*nf,shape=(nf,nv,6))
    if not np.isfinite(posed).all():
        raise ValueError('Nonfinite posed values')
    heights=posed[:,:,1].astype(np.float32).max(axis=1)
    idle=heights[:48].max()
    height=float(max(heights[:48].mean()*.931,10.7))
    radius=float(np.clip(height*.151,1.9,3.8))
    normal=max(heights[:175].max(),heights[215:].max())
    zoom=min(18.55,354/(max(normal,idle)))
    focus=min(zoom,354/heights[175:215].max())
    return heights,np.array([float('%.4f'%v) for v in (height,radius,zoom,focus)],dtype='<f4')

def one(archive,root,index,variant):
    started=time.perf_counter()
    actor=pf.ACTORS[index]
    name=f'form{index}_{variant}'
    blm=root/'blm'/(name+'.blm')
    ref=root/'bvg1'/(name+'.bvg')
    bvg=root/'bvg2'/(name+'.bvg')
    final=root/'data'/(name+'.bvg')
    with (root/'forms'/(name+'.log')).open('w',encoding='utf-8') as log,contextlib.redirect_stdout(log):
        cpk=FormCPK(Cpk(archive),actor,variant)
        raw=cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
        cmn=(pf.read_actions(raw,3),pf.MotionBank(raw,11))
        nv,nj=pf.build(cpk,actor,cmn,blm)
        joints=pf.anchor_points(cpk,actor,blm)
        batch.batch(blm,ref)
        nux=cpk.read(f'PAC/CMN/CH/{actor}/{actor}000.NUX')
        ubc_actor.convert(nux,blm,ref,bvg)
        heights,body=sizes(bvg)
        posebank.convert(bvg,final,False)
        tag,nv2,ni,nf,*_=posebank.validate_file(final)
        if tag!=b'BVG3' or nv2-nv not in (0,4):
            raise ValueError('Form did not retain mesh')
        np.savez(root/'forms'/(name+'.npz'),index=index,form=variant,joints=joints,body=body,heights=heights)
    return (f'{name} {actor} nv={nv2} nj={nj} ni={ni} nf={nf} bytes={final.stat().st_size} '
            f'height={body[0]:.4f} max={max(heights):.2f} seconds={time.perf_counter()-started:.2f}')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--out',type=Path,default=ROOT/'build')
    parser.add_argument('--workers',type=int,default=4,choices=range(1,5))
    parser.add_argument('--wardrobe',action='store_true',help='Export PAL costumes instead of transformations')
    parser.add_argument('--only',nargs='+',help='Optional subset, for example 0_1 11_4')
    args=parser.parse_args()
    jobs=(WARDROBE if args.wardrobe else FORMS) if not args.only else tuple(dict.fromkeys(tuple(map(int,key.split('_'))) for key in args.only))
    if not set(jobs).issubset(FORMS+WARDROBE):
        raise ValueError(jobs)
    for sub in ('blm','bvg1','bvg2','forms','data'):
        (args.out/sub).mkdir(parents=True,exist_ok=True)
    failed=[]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        tasks={pool.submit(one,args.archive,args.out,i,v):(i,v) for i,v in jobs}
        for task in as_completed(tasks):
            try:
                print(task.result(),flush=True)
            except Exception:
                failed.append(tasks[task])
                traceback.print_exc()
    if failed:
        raise SystemExit(f'Failed forms: {failed}')
    print(f'Validated {len(jobs)} forms')

if __name__=='__main__':
    main()
