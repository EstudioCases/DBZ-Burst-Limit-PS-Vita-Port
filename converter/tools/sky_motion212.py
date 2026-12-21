"""PAL background transition cameras and common motions at 60 ticks/s."""
from pathlib import Path
import numpy as np, struct, hashlib, csv, argparse
from pack_piece_movie import MotionBank, stock_cam, actor_library, read_actions
from cpk import Cpk
from animation import amb_records
ROOT=Path(__file__).resolve().parents[1]
def main(cp,out,check):
    bg=[bytes(r[2]) for r in amb_records(cp.read('PAC/CMN/BG/BBCMN/BBCMN.AMB'))]
    bank=MotionBank(bg[0])
    cams=stock_cam(bg[1],True)
    acts=read_actions(cp.read('PAC/CMN/CH/BCCMN/BCCMN.AMB'),3)
    acquire,pose=actor_library(cp,ROOT,acts,True)
    nums=list(range(2048,2055))+[2060,2061,2062]
    lengths=[33,73,73,29,60,67,67,119,60,41]
    offsets=[0,*np.cumsum(lengths).tolist()]
    header=[*offsets]
    data=bytearray(384)
    for num in (0,1,2,3,4,10,11,12):
        view,lens=cams[num]
        mat=np.hstack((view[:,:3].transpose(0,2,1).reshape(-1,12),lens))
        if num in (3,11):mat=mat[:60]
        assert np.isfinite(mat).all()
        header.append(len(data));data.extend(mat.astype('<f4').tobytes())
    for r in csv.DictReader(open(ROOT/'tests/models.tsv'),delimiter='\t'):
        code=r['name'][2:];form=int(r['code'])
        _,rig,used,_=acquire(code,form)
        header.append(len(data))
        for num,n in zip(nums,lengths):
            mat=pose(code,form,num,bank)[0]
            assert len(mat)>=n and len(used)<=192
            data.extend(mat[:n,:,:3].transpose(0,1,3,2).astype('<f4').tobytes())
        pose.cache_clear()
        print(r['model'],code,form,len(used),len(data),flush=True)
    header.append(len(data))
    struct.pack_into('<4sI78I',data,0,b'SMV1',58,*header)
    if check:assert hashlib.sha256(data).digest()==hashlib.sha256(out.read_bytes()).digest()
    else:out.write_bytes(data)
    print(hashlib.sha256(data).hexdigest())
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cpk',type=Path);p.add_argument('--check',action='store_true')
    p.add_argument('--out',type=Path,default=ROOT/'build/data/sky212.bmv')
    a=p.parse_args();main(Cpk(a.cpk),a.out,a.check)
