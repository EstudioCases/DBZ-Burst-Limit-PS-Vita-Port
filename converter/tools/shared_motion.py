"""PAL bank 16 body and camera-node transforms in actor-local space."""
from catalogue import lookup
from dataclasses import replace
import numpy as np
if __package__:
    from .animation import MotionBank, _xyz_to_quat
else:
    from animation import MotionBank, _xyz_to_quat


# Table 826C2DC8 + i*4, i=21..24. PAL 8216CFA0..8216D068 reads the world
# translations of the looked-up points. The indices are NOT bone numbers.
CAMERA=('NCAMTARGET','NCAML','NCAMC','NCAMR')


def shared_bank(cpk):
    return MotionBank(cpk.read('PAC/CMN/DR/DR_CMN.AMB'),1016)


def size_class(catalogue,actor_index_pal,logical_state):
    actor,state=int(actor_index_pal),int(logical_state)
    if not 0<=actor<21 or not 0<=state<8:
        raise ValueError('Invalid actor or state')
    return lookup('sizes')[actor][state]


def effective_clips(shot,classes):
    """Return timed 0x1A commands. classes maps SPX actor slot -> size class.

    In the 108 PAL story plans, every conditional is an actor size test
    on SPX local 0x3c. A selected branch replaces any previous assignment
    to the same actor on that tick. Unknown stack arguments are excluded
    (not reinterpreted as a clip index). Non-16 banks are retained.
    """
    chosen={}
    for q in shot['commands']+shot['conditional']:
        if q['op']!=0x1a or len(q['args'])!=3 or None in q['args']:
            continue
        actor=q['args'][0]
        if q.get('conditions'):
            if any(k!=0x3c for k,_ in q['conditions']):
                raise ValueError(f'Unsupported SPX guard at {q["offset"]}')
            size=classes[actor]
            if size not in range(4):
                raise ValueError(f'Invalid SPX class for actor {actor}')
            if any(size!=expected for _,expected in q['conditions']):
                continue
        key=(q['at'],actor)
        prev=chosen.get(key)
        if prev is None or prev['offset']<q['offset']:
            chosen[key]=q
    return sorted(chosen.values(),key=lambda q:(q['at'],q['offset']))


def _prefix(rig):
    root=[n[:-6] for n in rig.names if n.endswith('_WAIST')]
    if len(root)!=1 or len(root[0])!=3:
        raise ValueError('Expected exactly one PAL actor WAIST')
    return root[0]


def camera_joints(rig):
    pref='X'+_prefix(rig)+'_'
    return np.array([rig.names.index(pref+node) for node in CAMERA],np.intp)


def retarget(rig,clip):
    """Rename only shared AMM labels. The target's own bind pose remains."""
    prefix=_prefix(rig)
    known=set(rig.names)
    def map_names(names):
        out=[]
        for name in names:
            if name.startswith('GOK_'):
                name=prefix+name[3:]
                if name not in known:
                    raise ValueError(f'Missing body joint {name}')
            elif name.startswith('XGOK_'):
                # Suit or face helpers have no counterpart on some actors.
                name='X'+prefix+name[4:]
            else:
                raise ValueError(f'Not a shared GOK track {name}')
            out.append(name)
        return out
    return replace(clip,rotation_bones=map_names(clip.rotation_bones),
                   translation_bones=map_names(clip.translation_bones))


def shared_quat(rig,clip):
    """Local xyzw quaternions, shape [n,4,4], for points 21,22,23,24."""
    ids=camera_joints(rig)
    out=np.broadcast_to(rig.rotations[ids],(clip.frames,4,4)).copy()
    for i,name in enumerate(CAMERA):
        bone='XGOK_'+name
        if bone in clip.rotation_bones:
            out[:,i]=_xyz_to_quat(clip.angles[:,clip.rotation_bones.index(bone)])
    return out


def _world(rig,source,interleave=False,shared=True):
    """Vector equivalent of clip.sample(), using the target's scale and TRS."""
    clip=retarget(rig,source) if shared else source
    n,m=clip.frames,len(rig.names)
    names={s:i for i,s in enumerate(rig.names)}
    tr=np.broadcast_to(rig.translations,(n,m,3)).copy()
    rot=np.broadcast_to(rig.rotations,(n,m,4)).copy()
    qr=_xyz_to_quat(clip.angles.reshape(-1,3)).reshape(n,-1,4)
    for i,name in enumerate(clip.rotation_bones):
        if name in names:
            rot[:,names[name]]=qr[:,i]
    for i,name in enumerate(clip.translation_bones):
        if name in names:
            tr[:,names[name]]+=clip.positions[:,i]
    if interleave:
        # Insert a local rotation halfway through the short arc. Preserve
        # exact endpoints. The final pose is held unless a loop is flagged.
        qt=rot.astype(np.float64)
        qt/=np.maximum(1e-10,np.linalg.norm(qt,axis=2,keepdims=True))
        dot=(qt[:-1]*qt[1:]).sum(axis=2,keepdims=True)
        rot=np.repeat(rot,2,axis=0);tr=np.repeat(tr,2,axis=0)
        rot[1:-1:2]=qt[:-1]+np.where(dot<0,-1.,1.)*qt[1:]
        tr[1:-1:2]=(tr[::2][:-1]+tr[2::2])*.5
        n*=2
    q=rot.astype(np.float64).reshape(-1,4)
    x,y,z,w=(q/np.maximum(1e-10,np.linalg.norm(q,axis=1,keepdims=True))).T
    local=np.zeros((n,m,4,4),np.float64)
    local[:,:,:3,:3]=np.stack((
        1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w),
        2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w),
        2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)),1).reshape(n,m,3,3)*rig.scales[None,:,None,:]
    local[:,:,:3,3]=tr
    local[:,:,3,3]=1
    for j,parent in enumerate(rig.parents):
        if not -1<=parent<j:
            raise ValueError('Invalid hierarchy')
        if parent>=0:
            local[:,j]=local[:,parent]@local[:,j]
    if not np.isfinite(local).all():
        raise ValueError('Non-finite PAL transforms')
    return local.astype('f4')


def shared_world(rig,used,clip,interleave=False):
    return _world(rig,clip,interleave)[:,used]


def shared_track(rig,used,clip):
    """Drop-in drama_motion.track for bank 16. Returns [n,len(used),4,4]."""
    return shared_world(rig,used,clip)@rig.inverse_bind[used]


def shared_pose(rig,used,clip):
    """Return skin palettes and camera points [n,4,3] from one traversal."""
    world=_world(rig,clip)
    return world[:,used]@rig.inverse_bind[used],world[:,camera_joints(rig)][:,:,:3,3]
