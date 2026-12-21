"""SPX 50. PAL common BSK, AMM and AMC with 60 Hz local-pose sampling."""
from pathlib import Path
import os,hashlib,struct,csv,argparse
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
from cpk import Cpk
from pack_piece_movie import actor_library,stock_cam,MotionBank,read_actions,amb_records,screen
from scene_face import load_models
ROOT=Path(__file__).resolve().parents[1]
SLOTS=[210,*range(420,444),450,722,752,782,783,790,791,832,834,836,837,838,840,842,843,844,846,847,849,850,852,856,860]
assert len(SLOTS)==48
def rotations(r):
    # Largest-component branch avoids division by zero at a half turn.
    xx,xy,xz,yx,yy,yz,zx,zy,zz=np.moveaxis(r.reshape(*r.shape[:2],9),-1,0)
    q=np.stack((1+xx-yy-zz,1-xx+yy-zz,1-xx-yy+zz,1+xx+yy+zz),axis=-1)
    cross=(xy+yx,xz+zx,yz+zy,zy-yz,xz-zx,yx-xy)
    idx=q.argmax(-1)
    for k,(i,j) in enumerate(((0,1),(0,2),(1,2),(0,3),(1,3),(2,3))):
        np.copyto(q[...,i],cross[k],where=idx==j)
        np.copyto(q[...,j],cross[k],where=idx==i)
    q/=np.linalg.norm(q,axis=-1,keepdims=True)
    return np.rint(q*32767).astype('<i2')

def aliases(m):
    # Retargeted accessories inherit their parent when there is no
    # local motion. Verify across the entire clip before sharing.
    n,j=m.shape[:2]
    first=m[0].reshape(j,12)
    diff=np.max(abs(first[:,None,:]-first[None,:,:]),axis=2)
    parents=[];remap=[]
    for i in range(j):
        for k in np.flatnonzero(diff[i,parents]<.00015):
            if np.max(abs(m[:,i]-m[:,parents[k]]))<.00015:
                remap.append(k);break
        else:remap.append(len(parents));parents.append(i)
    return parents,bytes(remap)

def cameras(slot,pts,ang):
    # SPX 97 uses NCAMC for the two overlaid panes. SPX 93 uses
    # NCAMR or NCAML according to 71. Other shots use BCCMN AMC.
    which=(2,) if slot in (782,783,790,791,856,860) else (3,1) if slot in (832,834,836,837,850) else ()
    out=np.empty((len(pts),len(which),16),'<f4')
    for j,k in enumerate(which):
        for i,p in enumerate(pts):
            v,l=screen(p[k],p[0],*ang[i,k])
            out[i,j,:12]=v[:3].T.ravel()
            out[i,j,12:]=l
    assert np.isfinite(out).all()
    return out

def encode(s,action,face_lookup,result):
    mat,pts,ang=result
    mat=mat[:,:,:3]
    nc=cameras(s,pts,ang)
    n,nj=mat.shape[:2]
    pace=1 if 420<=s<444 else 2
    sel=np.zeros(n,'<u4')
    for e in action.events(6):
        if e.words[0]==2:sel[e.frame*pace:]=face_lookup.get(e.words[1],0)
    ix,remap=aliases(mat)
    small=mat[:,ix]
    num=len(ix)
    joints=np.empty((n,num),dtype=[('q','<i2',4),('p','<f4',3)])
    r=small[:,:,:,:3]
    assert np.max(abs(r@r.transpose(0,1,3,2)-np.eye(3)))<.0002
    joints['q']=rotations(r)
    joints['p']=small[:,:,:,3]
    rec=struct.pack('<4H192s',n,nj,num,nc.shape[1],remap)
    buf=np.concatenate((sel.view('u1').reshape(n,4),nc.view('u1').reshape(n,-1),
                        joints.view('u1').reshape(n,-1)),axis=1)
    assert nj<=192 and buf.shape[1]==4+nc.shape[1]*64+num*20
    return rec+buf.tobytes()

def trajectories(bank,actions):
    # 821A4010. BSK 420..443 are relative to the moving WAIST tracks.
    # These are authored once in world units, independent of character.
    from animation import _xyz_to_quat
    data=[]
    for direction in range(2):
        for role in range(2):
            for variant in range(3):
                slot=912+30*direction+15*role+variant
                action=actions[slot]
                assert [(e.frame,e.words[0]) for e in action.events(4)]==[(0,0x3f000000)]
                clip=bank.clip(action.motion)
                assert clip.frames==150 and clip.translation_bones==['GOK_WAIST']
                k=clip.rotation_bones.index('GOK_WAIST')
                q=_xyz_to_quat(clip.angles[:,k]).astype(np.float64)
                q/=np.linalg.norm(q,axis=1,keepdims=True)
                pos=clip.positions[:,0]
                rot=np.repeat(q,2,axis=0)
                tr=np.repeat(pos,2,axis=0)
                dot=(q[:-1]*q[1:]).sum(axis=1,keepdims=True)
                rot[1:-1:2]=q[:-1]+np.where(dot<0,-1.,1.)*q[1:]
                tr[1:-1:2]=(pos[:-1]+pos[1:])*.5
                x,y,z,w=(rot/np.linalg.norm(rot,axis=1,keepdims=True)).T
                view=np.stack((1-2*(y*y+z*z),2*(x*y+z*w),2*(x*z-y*w),
                               2*(x*y-z*w),1-2*(x*x+z*z),2*(y*z+x*w),
                               2*(x*z+y*w),2*(y*z-x*w),1-2*(x*x+y*y),*tr.T),1)
                assert view.shape==(300,12) and np.isfinite(view).all()
                data.append(view)
    return np.asarray(data,'<f4')

def build(pack,dest,limit=58):
    cm=pack.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    bank=MotionBank(cm,11)
    actions=read_actions(cm,3)
    cameras=stock_cam(next(bytes(b)for k,kind,b in amb_records(cm)if kind==5 and k==0),True)
    _,full=actor_library(pack,ROOT,actions,False)
    _,half=actor_library(pack,ROOT,actions,True)
    models=load_models(ROOT/'tests/models.tsv',ROOT/'build/data/faces.bin')
    cache={}
    directory=[];shots=[]
    hsize=(4+17+48+48*58)*4
    dest.seek(hsize)
    for i in range(16):
        v,l=cameras[i]
        m=np.hstack((v[:,:3].transpose(0,2,1).reshape(-1,12),l))
        assert np.isfinite(m).all()
        shots.append(dest.tell());dest.write(m.astype('<f4').tobytes())
    shots.append(dest.tell())
    for i,row in enumerate(csv.DictReader(open(ROOT/'tests/models.tsv'),delimiter='\t')):
        if i>=limit:break
        code=row['name'][2:];form=int(row['code'])
        assert i==int(row['model'])
        faces=models[row['name']+row['code']]
        for s in SLOTS:
            action=actions[s]
            sample=full if 420<=s<444 else half
            rec=encode(s,action,faces,sample(code,form,s,bank))
            key=hashlib.sha256(rec).digest()
            if key not in cache:
                cache[key]=dest.tell()
                dest.write(rec)
            directory.append(cache[key])
        print(i,code,form,dest.tell(),flush=True)
        full.cache_clear();half.cache_clear()
    dest.write(trajectories(bank,actions).tobytes())
    size=dest.tell()
    if limit==58:
        assert len(directory)==58*48 and size<=350000000,size
        dest.seek(0)
        dest.write(struct.pack('<4s3I17I48I2784I',b'CMV1',58,48,size,*shots,*SLOTS,*directory))
        assert dest.tell()==hsize

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cpk',type=Path)
    p.add_argument('--out',type=Path,default=ROOT/'build/data/contest213.bmv')
    args=p.parse_args()
    with args.out.open('wb') as f:build(Cpk(args.cpk),f)
