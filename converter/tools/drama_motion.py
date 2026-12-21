"""Convert authored PAL AMM tracks and AMC cameras into a native per-shot palette."""
from pathlib import Path
import sys,os,struct,json,csv,math,re,argparse
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
from cpk import Cpk
from mesh import amb_records,read_skeleton,read_nux,bind_face
from animation import MotionBank,_xyz_to_quat
from pack_fighters import ACTORS
ROOT=Path(__file__).resolve().parents[1]
SKIN=np.dtype([('pos','<f4',3),('norm','<f4',3),('weights','<f4',4),('joints','<u2',4)])
assert SKIN.itemsize==48

def camera(buf,step=1):
    size,at=struct.unpack_from('>2I',buf,16)
    shots=[]
    for i in range(size):
        n,nch,offset=struct.unpack_from('>2HI',buf,at+i*8)
        if not n:continue
        ch={}
        for j in range(nch):
            k,wide,num,fmt,ts,vs=struct.unpack_from('>4H2I',buf,offset+j*16)
            assert k in (3,4,5,6) and wide<2 and fmt in (0,1) and num>0,(i,k,wide,num,fmt)
            times=np.frombuffer(buf,'>u2' if wide else 'u1',num,ts)
            values=np.frombuffer(buf,'>f4',num*(3 if k<=4 else 1),vs).reshape(num,-1)
            ch[k]=np.column_stack([np.interp(np.arange(step*(n-1)+1)/step,times,x) for x in values.T])
        n=len(ch[3])
        eye,look=ch[3],ch[4]
        roll=ch.get(5,np.zeros((n,1)))
        fov=ch[6].reshape(-1)
        def unit(vec):
            return vec/np.maximum(np.linalg.norm(vec,axis=-1,keepdims=True),1e-8)
        forward=unit(look-eye)
        right=unit(np.cross(forward,[0.,1.,0.]))
        up=np.cross(right,forward)
        x=right*np.cos(roll)+up*np.sin(roll)
        y=up*np.cos(roll)-right*np.sin(roll)
        mat=np.zeros((n,4,4))
        mat[:,:3,:3]=np.stack((x,y,forward),1)
        mat[:,:3,3]=-np.einsum('nij,nj->ni',mat[:,:3,:3],eye)
        mat[:,3,3]=1
        cot=1/np.tan(np.clip(fov,.02,3.04)*.5)
        lens=np.column_stack((cot*(544/960),cot,-.08*forward[:,0],-.004*forward[:,1]))
        assert np.isfinite(mat).all() and np.isfinite(lens).all()
        shots.append((mat,lens))
    return shots

def mesh(c,code,form,data):
    aid=ACTORS.index('BC'+code)
    stem=f'PAC/CMN/CH/BC{code}/BC{code}{form:03}'
    rig=read_skeleton(c.read(stem+'.AMB'))
    mesh=bind_face(read_nux(c.read(stem+'.NUX')),rig,0)
    filename=data/(f'fighter{aid}.bvg' if not form else f'form{aid}_{form}.bvg')
    with filename.open('rb') as f:
        typ,nv,ni,nf,w,h,rw,rh=struct.unpack('<4s7I',f.read(32))
        assert typ in (b'BVG3',b'BVG4',b'BVG5') and w==h==2048
        f.seek(2*376+w*h+rw*rh*4,1)
        current=np.frombuffer(f.read(ni*2),'<u2')
    orig=np.empty(ni,'<u2')
    skin=np.zeros(nv,dtype=SKIN)
    k=l=0
    for g in mesh:
        n=len(g.positions);m=g.triangles.size
        orig[l:l+m]=k+g.triangles.ravel()
        p=skin[k:k+n]
        p['pos']=g.positions
        p['norm']=g.normals
        p['joints']=g.bones
        p['weights']=g.weights
        l+=m;k+=n
    assert l==ni and k<=nv and current.max()<nv and orig.max()<k
    # Extra vertices at tile edges inherit the exact skin of the source.
    if not np.array_equal(current,orig):
        mapping=np.arange(nv)
        mapping[current]=orig
        assert np.array_equal(mapping[current],orig)
        skin=skin[mapping]
    assert np.allclose(skin['weights'].sum(axis=1),1,atol=.002)
    nz=skin['weights']!=0
    used=np.unique(skin['joints'][nz])
    lut=np.zeros(len(rig.names),'<u2');lut[used]=np.arange(len(used))
    skin['joints']=lut[skin['joints']]
    assert len(used)<=512 and nv<=20000
    return aid,rig,used,skin

def track(rig,used,clip,world_only=False):
    # Vectorized equivalent of Clip.local and Skeleton.matrices at integer frames.
    n=clip.frames;m=len(rig.names)
    tr=np.broadcast_to(rig.translations,(n,m,3)).copy()
    rot=np.broadcast_to(rig.rotations,(n,m,4)).copy()
    names={s:i for i,s in enumerate(rig.names)}
    qr=_xyz_to_quat(clip.angles.reshape(-1,3)).reshape(n,-1,4)
    for i,name in enumerate(clip.rotation_bones):
        if name in names:rot[:,names[name]]=qr[:,i]
    for i,name in enumerate(clip.translation_bones):
        if name in names:tr[:,names[name]]+=clip.positions[:,i]
    q=np.asarray(rot,dtype=np.float64).reshape(-1,4)
    x,y,z,w=(q/np.maximum(1e-10,np.linalg.norm(q,axis=1,keepdims=True))).T
    local=np.zeros((n,m,4,4),np.float64)
    local[:,:,:3,:3]=np.stack((
        1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w),
        2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w),
        2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)),1).reshape(n,m,3,3)*np.asarray(rig.scales)[None,:,None,:]
    local[:,:,:3,3]=tr
    local[:,:,3,3]=1
    for j,parent in enumerate(rig.parents):
        if parent>=0:local[:,j]=local[:,parent]@local[:,j]
    if world_only:return local.astype('f4')
    out=local[:,used].astype('f4')@rig.inverse_bind[used]
    assert np.isfinite(out).all()
    return out
