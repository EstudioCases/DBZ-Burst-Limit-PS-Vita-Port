"""Build the common motion bank scenes from PAL director commands."""
from catalogue import lookup
from pathlib import Path
import math,struct,sys,os,json,csv,functools,argparse
os.environ['OPENBLAS_NUM_THREADS']='1'
from drama_motion import ROOT,mesh,camera,Cpk,np,amb_records,ACTORS
from shared_motion import shared_bank,shared_pose,size_class,effective_clips,CAMERA
CODES='GOK GHS GHM VGT KLL TRX PIC TSH YMC RAD NAP GNY RCM FRZ 16G 17G 18G CEL SBM BRL BDK'.split()
def screen(eye,target,pitch,roll):
    fwd=target-eye
    fwd=fwd/max(.000001,np.linalg.norm(fwd))
    right=np.cross(fwd,(0.,1.,0.))
    right/=max(.000001,np.linalg.norm(right))
    up=np.cross(right,fwd)
    cs,sn=math.cos(roll),math.sin(roll)
    view=np.eye(4)
    view[:3,:3]=np.stack((cs*right+sn*up,cs*up-sn*right,fwd))
    view[:3,3]=-view[:3,:3]@eye
    cot=1/math.tan(.5*max(math.radians(5),min(pitch,math.radians(175))))
    return view,np.array([cot*544/960,cot,-.08*fwd[0],-.004*fwd[1]])
def members(img,episode,active):
    cast=lookup('cast')[episode-1]
    for side in sorted(active):
        if str(side) not in cast:continue
        who,suit,model,size=cast[str(side)]
        yield side,CODES[who],10*suit+model,size
def actor_transform(p,yaw):
    theta=math.trunc(yaw*65536/360)*(math.pi/32768)
    co,si=math.cos(theta),math.sin(theta)
    return np.array([[co,0,si,p[0]],[0,1,0,p[1]],[-si,0,co,p[2]],[0,0,0,1]],float)
def angles(clip):
    # Local X selects the aperture, Z sets the roll of the eye node.
    out=np.zeros((clip.frames,4,2))
    out[:,:,0]=math.radians(25)
    for i,node in enumerate(CAMERA[1:],1):
        bone='XGOK_'+node
        if bone not in clip.rotation_bones:continue
        axes=clip.angles[:,clip.rotation_bones.index(bone)][:,[0,2]]
        # Binary turns use the raw Euler track. Keep the 1 degree
        # correction only on the unwrapped branch from the PAL reader.
        turn=np.remainder(axes,2*np.pi)
        raw=np.rad2deg(turn)
        wrap=np.cumsum(np.abs(np.diff(raw,axis=0,prepend=np.zeros((1,2))))>180.,axis=0)%2
        value=np.deg2rad(np.where(wrap,360.,1.)-raw)
        out[:,i,0]=-value[:,0]
        out[:,i,1]=value[:,1]
    return out
def render(source,acquire,pose,cam,key,scene,file,local=False):
    tracks=scene['shots']
    visible={int(ref[0]) for s in tracks for ref in s['clips']}
    visible.update(q['args'][0] for s in tracks for q in s['conditional'] if q['op']==26)
    cast={};classes={};stride=32
    start=file.tell()
    N=(scene['ticks']+1)//2
    for slot,code,form,cls in members(source,scene['episode'],visible):
        classes[slot]=cls
        aid,rig,used,skin=acquire(code,form)
        cast[slot]=dict(code=code,form=form,i=len(cast),visible=True,pose=None,p=np.zeros(3),yaw=0,T=np.eye(4))
        file.write(struct.pack('<4I',aid,form,len(skin),len(used)))
        file.write(skin.tobytes())
        stride+=len(used)*64
    assert 0<len(cast)<=4 and stride<131072,(key,visible)
    addr=file.tell()
    file.write(bytes(4*N))
    offsets=[];prior=None;num=0
    lastcam=None;lastview=None
    for ordinal,shot in enumerate(tracks):
        setup=shot['camera']
        if setup:lastcam=setup
        commands=[c for c in shot['commands'] if c['op'] in (16,17,68)]
        commands+=effective_clips(shot,classes)
        commands.sort(key=lambda c:c['at'])  # preserve SPX call order on each tick
        next_cmd=0
        for frame in range((shot['start']+1)//2,(shot['end']+1)//2):
            assert frame==len(offsets)
            while next_cmd<len(commands) and commands[next_cmd]['at']<=2*frame:
                q=commands[next_cmd];next_cmd+=1
                op=q['op'];args=q['args']
                if args[0] not in cast:continue
                a=cast[args[0]]
                if op==68:a['visible']=bool(args[1])
                elif op in (16,17):
                    if op==16:a['p']=args[2:5]
                    else:a['yaw']=args[2]
                    a['T']=actor_transform(a['p'],a['yaw'])
                elif op==26:
                    motion=scene['motions'][str(args[2])]
                    if not local and motion['bank']!=16:continue
                    a['pose']=pose(a['code'],a['form'],motion['index'],motion['bank']) if local else pose(a['code'],a['form'],motion['index'])
                    a['since']=q['at'];a['loop']=bool(args[1]&8)
            for role,a in cast.items():
                if a['pose'] is None:continue
                n=len(a['pose'][0]);i=(2*frame-a['since'])//2
                a['sample']=i%n if a['loop'] else min(i,n-1)
            ct=lastcam;viewpair=None
            if local or (ct and ct[0]==4):
                index=ordinal if local and (not ct or ct[0]!=5) else ct[1]
                view,lens=cam[index]
                take=min(len(view)-1,(2*frame-shot['start'])//2)
                viewpair=(view[take],lens[take])
            elif ct and len(ct)>=7:
                dst,src=cast.get(ct[2]),cast.get(ct[4])
                if dst and src and src['pose'] is not None and dst['pose'] is not None:
                    def point(a,loc):
                        v=a['pose'][1][a['sample'],loc-21]
                        return a['T'][:3,:3]@v+a['T'][:3,3]
                    target=point(dst,ct[3]);eye=point(src,ct[5])
                    pitch,roll=src['pose'][2][src['sample'],ct[5]-21]
                    if np.linalg.norm(eye-target)>.01:viewpair=screen(eye,target,pitch,roll)
            if viewpair is not None:lastview=viewpair
            if lastview is None:viewpair=(np.eye(4),np.zeros(4))
            else:viewpair=lastview
            view,lens=viewpair
            transforms=[];mask=0
            for slot,a in cast.items():
                if not a['visible'] or a['pose'] is None or lastview is None:continue
                mat=a['pose'][0][a['sample']]
                projected=view@a['T']@mat
                transforms.append(projected[:,:3].transpose(0,2,1).astype('<f4').tobytes())
                mask|=1<<a['i']
            frame_data=struct.pack('<4f4I',*lens,mask,0,0,0)+b''.join(transforms)
            if mask:num+=1
            if prior!=frame_data:
                position=file.tell()
                file.write(frame_data)
                prior=frame_data
            offsets.append(position)
        # Run trailing visibility commands before the next change of camera.
        for q in commands[next_cmd:]:
            role=q['args'][0]
            if q['op']==68 and role in cast and q['at']<=shot['end']:
                cast[role]['visible']=bool(q['args'][1])
    assert len(offsets)==N
    end=file.tell();file.seek(addr);file.write(np.asarray(offsets,'<u4').tobytes());file.seek(end)
    print(key,'frames',num,N,'rigs',len(cast),'bytes',end-start,flush=True)
    return (start,N,len(cast),stride)
def run(archive,pal,dest,scene_file):
    script=json.loads(scene_file.read_text('utf8'))
    img=None
    c=Cpk(archive)
    bank=shared_bank(c)
    raw=next(bytes(b) for k,kind,b in amb_records(c.read('PAC/CMN/DR/DR_CMN.AMB')) if kind==5)
    keys=[i for i in range(struct.unpack_from('>I',raw,16)[0]) if struct.unpack_from('>H',raw,32+8*i)[0]]
    cam=dict(zip(keys,camera(raw)))
    @functools.lru_cache(maxsize=32)
    def acquire(code,form):
        file=ROOT/'build/data'/f'form{ACTORS.index("BC"+code)}_{form}.bvg'
        if form and not file.exists():
            print('model variant unavailable',code,form,flush=True)
            form=0
        return mesh(c,code,form,ROOT/'build/data')
    @functools.lru_cache(maxsize=48)
    def pose(code,form,index):
        aid,rig,used,skin=acquire(code,form)
        clip=bank.clip(index)
        mat,points=shared_pose(rig,used,clip)
        return mat,points,angles(clip)
    lookup=[(0,0,0,0)]*108
    with dest.open('wb') as f:
        f.write(struct.pack('<4s3I',b'ZMV2',108,0,0)+bytes(16*108))
        for key,item in script.items():
            idx=2*(item['episode']-1)+(item['phase']=='post')
            if any(x['bank']!=16 for x in item['motions'].values()):continue
            lookup[idx]=render(img,acquire,pose,cam,key,item,f)
            assert f.tell()<2**31
        f.seek(16)
        for ref in lookup:f.write(struct.pack('<4I',*ref))
    print(sum(x[0]!=0 for x in lookup),dest.stat().st_size)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('cpk',type=Path)
    ap.add_argument('--json',type=Path,default=ROOT/'tests/dialogue.json')
    ap.add_argument('--out',type=Path,default=ROOT/'build/data/shared.mot')
    args=ap.parse_args()
    run(args.cpk,None,args.out,args.json)
