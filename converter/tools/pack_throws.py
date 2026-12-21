"""Convert PAL paired throws to a compact runtime skeleton and script bank."""
from pathlib import Path
import struct,argparse,csv,hashlib
from dataclasses import replace
from drama_motion import Cpk,track,ACTORS,MotionBank,np,amb_records,_xyz_to_quat
from pack_poses import skeleton,dump
from combo_motion import layered,ground,read_actions,BODY_RECORD,JOINTS
from dialogue import calls
from ultimate_next import FORK
BASE=Path(__file__).resolve().parents[1]
SLOTS=(1500,1505,1506,2012,2017,2018)
N=58
HEADER=16+N*(4+6*4)
u=struct.unpack_from
def check(ok,why):
    if not ok: raise ValueError(why)
def spx(sp,program):
    start,z,n=u('>III',sp,16)
    j=u('>I',sp,start+program*4)[0]
    s=sp[z:]
    _,at,args=next(calls(s,j,j+20))
    check(args==[1505] and at<j, ('throw function',program,at,args))
    threads=[int.from_bytes(w[1],'little') for w in FORK.finditer(s,at,at+240)]
    check(len(threads) in (3,4),threads)
    events=[];ticks=0;release=None;reverse=None;link=[];view=None
    for role,off in enumerate(threads):
        tick=0
        for pc,op,v in calls(s,off,(threads+[off+560])[role+1]):
            if op==0x129:break # next SPX function
            if op==0 and v:tick+=v[0]
            if op==0x205:
                check(v[0]==1 and 0<v[2]<500,v)
                events.append((tick,v[1],v[2]))
            if role==1 and op==0:ticks=tick
            if role==2:
                if op==0x11 and tick==0:reverse=int(v[2]==180)
                if op==0x21:link.append((tick,*v[:4]))
                if op in (0x15,0x16,0x5b):
                    if op==0x5b:release=(tick,op,0,50.,0.,0.)
                    elif release:release=release[:5]+(v[-1],)
                    else:release=(tick,op,v[1],v[2],v[3],v[3])
            if role==3 and op==0x82:view=tick
    check(reverse in (0,1) and release and 0<release[0]<=ticks<=200,(reverse,release,ticks))
    check(not link or link==[(21,1,6,0,14),(159,1,-1,0,-1)],link)
    check(view==(65 if link else None),view)
    check(0<len(events)<=8 and events[-1][0]==release[0],events)
    return ticks,release,reverse,sorted(events)

def matrix(q):
    q=np.asarray(q,np.float64)
    x,y,z,w=np.moveaxis(q/np.maximum(np.linalg.norm(q,axis=-1,keepdims=True),1.e-10),-1,0)
    return np.stack((1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w),2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w),
                     2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)),axis=-1).reshape(*q.shape[:-1],3,3)

def pack_m(m):
    return m[...,:3,:].swapaxes(-2,-1).astype('<f4').tobytes()

def axis(name,code):
    return name.replace(code+'_','@_',1)
def rig_record(rig,used,code):
    nb=len(rig.names)
    check(nb<=320 and len(used)<=192,(code,nb,len(used)))
    ch=[axis(n,code) for n in rig.names]
    local=np.empty((nb,3,4),np.float32)
    local[:,:,:3]=matrix(rig.rotations)*np.asarray(rig.scales)[:,None,:]
    local[:,:,3]=rig.translations
    check(np.isfinite(local).all(),code)
    names=[x.split('_',1)[-1] for x in ch]
    marks=[names.index(n) for n in ('WAIST','NLA','LFOOT')]
    out=bytearray(struct.pack('<5I',nb,len(used),*marks))
    for i,p in enumerate(rig.parents):
        check(-1<=p<i,(code,i,p))
        out+=struct.pack('<i3f',p,*rig.scales[i])+pack_m(local[i])
    for i in used:out+=struct.pack('<I',i)+pack_m(rig.inverse_bind[i])
    return bytes(out),ch
def clip_data(clip,code):
    names=[axis(x,code) for x in clip.rotation_bones]
    pos=[axis(x,code) for x in clip.translation_bones]
    all_names=list(dict.fromkeys(names+pos))
    check(len(all_names)<=256 and len(all_names)==len(set(all_names)),len(all_names))
    qr=_xyz_to_quat(clip.angles.reshape(-1,3)).reshape(clip.frames,-1,4)
    local=np.zeros((clip.frames,len(all_names),3,4),np.float32)
    for k,j in enumerate(names):local[:,all_names.index(j),:,:3]=matrix(qr[:,k])
    for k,j in enumerate(pos):local[:,all_names.index(j),:,3]=clip.positions[:,k]
    check(np.isfinite(local).all(),clip.index)
    return local,{k:(i+1)|(0x10000 if k in names else 0)for i,k in enumerate(all_names)}
def figures(action):
    out=[]
    for e in action.events(6):
        if e.words[0]==2:out.append((e.frame,0 if e.words[1]==0xffffffff else e.words[1]))
    check(len(out)<=12 and all(0<=v<=8 for _,v in out),out)
    return out

def source(cpk,actor,common):
    stem=f'PAC/CMN/CH/{actor}/{actor}'
    d=cpk.read(stem+'M0.AMB')
    bank=MotionBank(d,BODY_RECORD.get(actor,12))
    h=cpk.read(stem+'M1.AMB');hands=[MotionBank(h,k)for k in range(2)]
    rec={k:bytes(v) for k,_,v in amb_records(d) if k in (2,3,4,5,6)}
    bcm=rec[3];root=u('>4H2I8H8I',bcm,16)
    children=[u('>4H2I8H8I',bcm,x)for x in u('>'+str(root[5]&65535)+'I',bcm,80)]
    check(any(q[1]==5 and q[10:12]==(1500,2012) for q in children),actor)
    out={}
    for profile in ([4,5] if actor=='BCFRZ' else [4]):
        bsk=rec[profile];ac=read_actions(bsk)
        if profile==5:
            check(all(ac[k].motion==read_actions(rec[6])[k].motion for k in SLOTS),actor)
        frames={}
        for slot in SLOTS:
            action=ac[slot]
            if slot in (1500,2012):
                check(action.bank==0 and action.motion in (7237,7238),slot)
                raw=common[action.motion]
                code=actor[2:]
                raw=replace(raw,rotation_bones=[n.replace('GOK_',code+'_',1)for n in raw.rotation_bones],
                            translation_bones=[n.replace('GOK_',code+'_',1)for n in raw.translation_bones])
                e,stop=action.events(1)
                profile_data=u('>4H',bsk,u('>I',bsk,28)[0]+160*e.words[0])
                check(profile_data[0]==0 and profile_data[2:]==(3,20+profile-4),profile_data)
                check((e.words[1]>>8)==0x203 and e.frame==10 and stop.frame<=15 and not stop.mode,e)
            else:
                check(action.bank==2,action)
                raw=bank.clip(action.motion)
            n=min(action.frame_limit or raw.frames,raw.frames)
            body=layered(raw,action,hands,n)
            mat,channels=clip_data(body,actor[2:])
            frames[slot]=(action,body,mat,channels)
        out[profile]=(frames,spx(rec[2],20+profile-4))
    return out
def fmt(x):
    return ('%.9g'%float(x)) + ('.0' if '.' not in ('%.9g'%float(x)) and 'e' not in ('%.9g'%float(x)) else '')+'f'
def group(items):return '{'+','.join(items)+'}'
def floats(items):return group(map(fmt,items))
def ints(items):return group(map(str,items))

def build(cpk,base,out,reference=None):
    dst=out/'build/data/throws.bmv';header=out/'vita/throw_motion.h'
    for d in (dst.parent,header.parent,out/'tests'):d.mkdir(parents=True,exist_ok=True)
    models=list(csv.DictReader((base/'tests/models.tsv').open(),delimiter='\t'))
    check(len(models)==N,len(models))
    cmn=MotionBank(cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB'),11)
    common={j:cmn.clip(j)for j in (7237,7238)}
    amv=(base/'build/data/combos.amv').open('rb');magic,n,*offsets=u('<4s59I',amv.read(240))
    check((magic,n)==(b'AMV1',58),magic)
    dirs=[None]*N;rigs=[None]*N
    bank=bytearray(HEADER);hashes={}
    def append(raw):
        tag=hashlib.sha256(raw).digest()
        if tag in hashes:return hashes[tag]
        pos=hashes[tag]=len(bank)
        bank.extend(raw)
        return pos
    for i,m in enumerate(models):
        actor=m['name'];stem=f'PAC/CMN/CH/{actor}/{actor}{m["code"]}'
        check(i==int(m['model']) and ACTORS[int(m['actor'])]==actor,(i,m))
        rig,used,bind=skeleton(cpk,stem,i,amv,offsets)
        raw,ch=rig_record(rig,used,actor[2:])
        dirs[i]=[append(raw)]
        rigs[i]=(rig,used,bind,ch)
    print('skeletons',len(rigs),'rig max',max(len(r[0].names)for r in rigs),flush=True)
    truth=reference.open('wb') if reference else None
    rows=[];cases=[None]*N;starts=[None]*N
    for actor in ACTORS:
        profiles=source(cpk,actor,common)
        for i,m in enumerate(models):
            if m['name']!=actor:continue
            profile=5 if actor=='BCFRZ' and int(m['code'])%10 in (1,2)else 4
            clips,script=profiles[profile]
            ticks,release,reverse,events=script
            rig,used,bind,ch=rigs[i]
            names=[x.split('_',1)[-1] for x in ch]
            waist=names.index('WAIST');table=[];face=[];roots=[];target=[]
            for idx,slot in enumerate(SLOTS):
                a,clip,local,keys=clips[slot]
                frames=clip.frames
                facekeys=figures(a)
                face.append(group([str(len(facekeys)),group([ints(ev)for ev in facekeys]) if facekeys else '{{0,0}}']))
                # The victim clip is retargeted to each actual opponent, using the
                # same prefix substitution as the original IMP1 paired motions.
                maps=[]
                for v in (rigs if idx%3==2 else (rigs[i],)):
                    mp=tuple(keys.get(k,0)for k in v[3])
                    check(mp[[n.split('_',1)[-1]for n in v[3]].index('WAIST')]>0,slot)
                    maps.append(append(struct.pack('<%dI'%len(mp),*mp)))
                if idx%3!=2:maps*=N
                off=append(pack_m(local))
                entry=struct.pack('<%dI'%(3+N),frames,len(keys),off,*maps)
                dirs[i].append(append(entry))
                if truth:
                    tick=10 if idx%3==0 else frames//2
                    targets=range(N) if i<21 and idx==2 else [(i+7)%N] if idx%3==2 else [i]
                    for victim in targets:
                        r,j,_,_=rigs[victim]
                        old=actor[2:]+'_';new=models[victim]['name'][2:]+'_'
                        sub=replace(clip,angles=clip.angles[tick:tick+1],positions=clip.positions[tick:tick+1],frames=1,
                           rotation_bones=[name.replace(old,new,1)for name in clip.rotation_bones],
                           translation_bones=[name.replace(old,new,1)for name in clip.translation_bones])
                        truth.write(struct.pack('<5I',i,idx,victim,tick,len(j)))
                        truth.write(pack_m(track(r,j,sub)))
                rows.append([i,actor,m['code'],profile,slot,a.motion,frames,off,20+profile-4,ticks,*release,sum(e[-1]for e in events),reverse])
                if idx%3==2:
                    # Slot 2018 may place WAIST at Y=0 instead of standing
                    # height. Measure the actual paired 1506 as vertical datum.
                    def hips(c):
                        j=c.translation_bones.index(actor[2:]+'_WAIST')
                        return c.positions[:,j]
                    w=hips(clip);v=w[min(len(w)-1,release[0])]-w[0]
                    target.append(floats((*v,hips(clips[1506][1])[0,1]-w[0,1])))
                    continue
                world=track(rig,used,clip,world_only=True)
                root=world[:,waist,:3,3].copy()
                if idx%3==1:
                    floor=ground(world[:1,used]@rig.inverse_bind[used],*bind)[0]
                    roots.append(floats((root[0,0],floor,root[0,2],*root[min(frames-1,release[0])],root[0,1])))
                    continue
                check(frames==39,frames)
                e,stop=a.events(1)
                joint=names.index(JOINTS[(e.words[1]>>8)&255])
                root[:,1]=ground(world[:,used]@rig.inverse_bind[used],*bind)
                part=world[e.frame:stop.frame,joint,:3,:]
                offs=np.asarray(u('>3h',struct.pack('>2I',*e.words[2:])),np.float32)*.1
                centers=part[:,:,:3]@offs+part[:,:,3]-root[e.frame:stop.frame]
                table.append(group([str(stop.frame),fmt((e.words[1]&255)*.1),group([floats(c)for c in centers]),group([floats(c) for c in root])]))
            starts[i]=group(table)
            cases[i]=group([str(4096 if profile==5 else 0),str(ticks),str(reverse),str(len(events)),str(release[0]),str(release[1]),str(release[2]),*map(fmt,release[3:]),group([ints(e)for e in events]),group(roots),group(target),group(face)])

        print(actor,len(bank),flush=True)
    for i,r in enumerate(dirs):struct.pack_into('<7I',bank,16+i*28,*r)
    struct.pack_into('<4sIII',bank,0,b'THR1',len(bank),N,6)
    if truth:truth.close()
    dst.write_bytes(bank)
    h='''/* Generated by pack_throws.py. SPX thread time, not AMM sample count, owns release. */
typedef struct { unsigned end; float radius, point[5][3],root[39][3]; } ThrowStart;
typedef struct { unsigned char n,k[12][2]; } ThrowFace;
typedef struct {
    unsigned alt,duration,reverse,count,release,op,mode;
    float distance,elevation,airElevation;
    unsigned short hit[8][3];
    float origin[2][7],target[2][4];
    ThrowFace face[6];
} ThrowScript;
static const ThrowScript throw_script[58]={
'''+',\n'.join(cases)+'\n};\nstatic const ThrowStart throw_start[58][2]={\n'+',\n'.join(starts)+'\n};\n'
    header.write_text(h,encoding='ascii')
    dump(out/'tests/throws.tsv','model actor form profile slot motion frames poseOffset spx ticks release op mode distance angle airAngle damage reverse',sorted(rows))
    print('THR1',len(bank),'bytes',len(rows),'clips')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cpk',type=Path)
    p.add_argument('--base',default=BASE,type=Path)
    p.add_argument('--out',default=BASE,type=Path)
    p.add_argument('--reference',type=Path,help='Optional short CPU differential fixture')
    args=p.parse_args()
    build(Cpk(args.cpk),args.base,args.out,args.reference)
