"""Bake the 240 PAL drama-card slots from BCCMN/SPX, at 30 samples/sec."""
from catalogue import lookup
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
from pathlib import Path
import numpy as np
import argparse, csv, io, struct, functools, math, sys
from collections import Counter
from dataclasses import replace
from animation import MotionBank,read_actions
from cpk import Cpk
from dialogue import motion_banks,shots
import drama_shared as ds
from drama_shared import actor_transform,effective_clips,screen
from shared_motion import shared_bank,size_class,shared_pose
from mesh import amb_records
import scene_face

def key_of(code):
    assert 100000<=code<400000
    return 'SFC'[code//100000-1]+f'{(code//1000)%100:02}_{code%1000:03}'

def cast_for(img,episode,side,roles):
    cast=lookup('cast')[episode-1]
    for slot in sorted(roles):
        who,suit,form,size=cast[str(64*side+slot)]
        if who==18 and suit==1:suit=0
        yield slot,ds.CODES[who],10*suit+form,size


def stock_cam(raw,native60=False):
    n,base=struct.unpack_from('>2I',raw,16)
    slots=[i for i in range(n) if struct.unpack_from('>H',raw,base+8*i)[0]]
    dec=ds.camera(raw,2 if native60 else 1)
    assert len(slots)==len(dec)
    return dict(zip(slots,dec))

def open_plan(c,key,common,banks,mb,native60=False):
    data=c.read('PAC/CMN/DR/'+key+'.AMB')
    off,size=struct.unpack_from('>2I',data,32)
    assert data[off:off+4]==b'#SPX',key
    ticks,plan=shots(data[off:off+size])
    clips={str(z['args'][2]):mb[z['args'][2]] for beat in plan
           for z in beat['commands']+beat['conditional'] if z['op']==26 and None not in z['args']}
    cams={4:common}
    for tag,kind,raw in amb_records(data):
        if kind==3:banks[tag-1000]=MotionBank(bytes(raw))
        if kind==5:cams[5]=stock_cam(bytes(raw),native60)
    assert {q['bank'] for q in clips.values()}<=set(banks),key
    assert ticks and plan[0]['start']==0 and plan[-1]['end']==ticks,key
    return dict(ticks=ticks,shots=plan,motions=clips),cams

def pieces(rows):
    for i,r in enumerate(rows):
        code=int(r['id'])
        yield i,code,int(r['episode']),int(r['side']),key_of(code) if code<400000 else None

def actor_library(c,base,actions,native60=False):
    from drama_motion import track
    @functools.lru_cache(maxsize=54)
    def acquire(code,form):
        return ds.mesh(c,code,form,base/'build/data')
    @functools.lru_cache(maxsize=24)
    def fingers(code):
        raw=c.read(f'PAC/CMN/CH/BC{code}/BC{code}M1.AMB')
        return [MotionBank(raw,i) for i in (0,1)]
    @functools.lru_cache(maxsize=512)
    def flex(code,form,h,sel):
        _,rig,used,_=acquire(code,form)
        anchor=code+('_LHANDROT' if h==0 else '_RHANDROT')
        cl=fingers(code)[h].clip(sel)
        assert not cl.positions.size and np.all(cl.angles==cl.angles[0])
        names=set(cl.rotation_bones)
        dst=[i for i,j in enumerate(used) if rig.names[j] in names]
        assert dst,(code,form,sel,h)
        src=[rig.names[j] for j in used].index(anchor)
        mat=track(rig,used,cl)[0]
        assert np.max(np.abs(mat[src]-np.eye(4)))<1e-4
        return dst,src,mat[dst]
    @functools.lru_cache(maxsize=56)
    def pose(code,form,num,bank):
        # #AMM in DR_CMN uses GOK-labelled humanoid joints. Local AMMs
        # can instead label the actual skeleton. Normalize the labels
        # before retargeting the shared hierarchy and camera joints.
        _,rig,used,_=acquire(code,form)
        action=actions[num]
        clip=bank.clip(action.motion)
        def canon(names):
            out=[]
            for name in names:
                pre,sep,suffix=name.partition('_')
                assert sep and pre in (code,'X'+code,'GOK','XGOK'),(code,num,name)
                out.append(('X' if len(pre)==4 else '')+'GOK_'+suffix)
            return out
        clip=replace(clip,rotation_bones=canon(clip.rotation_bones),translation_bones=canon(clip.translation_bones))
        ang=ds.angles(clip)
        if native60:
            from shared_motion import _world,camera_joints
            pace=[(e.frame,e.words[0]) for e in action.events(4)]
            if 2048<=num<=2062:
                assert pace==[(0,1056964608),(clip.frames-1,1065353216)],(code,num,pace)
            else:assert pace==([(0,1056964608)] if num!=2344 else []),(code,num,pace)
            # Every piece except the actual attack of #2344 advances one
            # AMM sample in two PAL ticks. Interpolate joint transforms in
            # local space before evaluating children or the bone camera.
            step=2 if pace else 1
            world=_world(rig,clip,interleave=step==2)
            mat=world[:,used]@rig.inverse_bind[used]
            points=world[:,camera_joints(rig)][:,:,:3,3]
            if step==2:
                ang=np.repeat(ang,2,axis=0)
                ang[1:-1:2]+=.5*((ang[2::2]-ang[:-2:2]+np.pi)%(2*np.pi)-np.pi)
        else:
            step=1
            mat,points=shared_pose(rig,used,clip)
        # 821B5330, 821B5A50. BSK6, left and right reset to selector 0.
        # -1 preserves the finger channels authored in the AMM itself.
        keys=np.zeros((len(mat),2),dtype='i4')
        for q in action.events(6):
            h,sel=q.words[:2]
            if h<2:
                if sel==0xffffffff:sel=-1
                assert -1<=sel<=6 and 0<=q.frame<clip.frames,(code,num,h,sel,q.frame)
                keys[q.frame*step:,h]=sel
        for h in range(2):
            for sel in np.unique(keys[:,h]):
                if sel<0:continue
                dst,src,bind=flex(code,form,h,int(sel))
                at=np.flatnonzero(keys[:,h]==sel)
                mat[at[:,None],dst]=mat[at,src,None]@bind[None]
        assert np.isfinite(mat).all()
        return mat,points,ang
    return acquire,pose

def render(source,acquire,pose,cam,key,scene,file,banks,native60=False):
    views=[]
    tracks=scene['shots']
    visible={int(ref[0]) for s in tracks for ref in s['clips']}
    visible.update(q['args'][0] for s in tracks for q in s['conditional'] if q['op']==26)
    cast={};classes={};stride=32
    start=file.tell()
    step=1 if native60 else 2
    N=(scene['ticks']+step-1)//step
    for slot,code,form,cls in cast_for(source,scene['episode'],scene['side'],visible):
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
        for frame in range((shot['start']+step-1)//step,(shot['end']+step-1)//step):
            assert frame==len(offsets)
            while next_cmd<len(commands) and commands[next_cmd]['at']<=step*frame:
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
                    a['pose']=pose(a['code'],a['form'],args[2],banks[motion['bank']])
                    a['since']=q['at'];a['loop']=bool(args[1]&8)
            for role,a in cast.items():
                if a['pose'] is None:continue
                n=len(a['pose'][0]);i=(step*frame-a['since'])//step
                a['sample']=i%n if a['loop'] else min(i,n-1)
            ct=lastcam;viewpair=None
            if ct and len(ct)==3:
                view,lens=cam[ct[0]][ct[1]]
                take=min(len(view)-1,(step*frame-shot['start'])//step)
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
            if lastview is None:
                # The 0x214 insert hides both actors. No bone camera
                # exists during that leader. Hold the first real view.
                assert key in ('S05_102','C21_102','C23_102') and not any(a['visible'] for a in cast.values()),(key,frame,ct)
                viewpair=np.eye(4),np.zeros(4)
            else:viewpair=lastview
            view,lens=viewpair
            views.append(np.r_[view[:3,:4].ravel(),lens])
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
    if views[0][12]==0:
        lead=next(i for i,v in enumerate(views) if v[12]>0)
        assert lead in ((65,66) if native60 else (33,)) and all(p==offsets[0]for p in offsets[:lead])
        for k in range(lead):views[k]=views[lead]
        file.seek(offsets[0]);file.write(np.asarray(views[lead][12:],'<f4').tobytes());file.seek(0,2)
    end=file.tell();file.seek(addr);file.write(np.asarray(offsets,'<u4').tobytes());file.seek(end)
    print(key,'frames',num,N,'rigs',len(cast),'bytes',end-start,flush=True)
    return (start,N,len(cast),stride),np.asarray(views,"<f4"),cast,classes,offsets


def run(cpk,image,src,out,header,report,check):
    img=None
    c=Cpk(cpk)
    common=c.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    actions=read_actions(common,4)
    mb=motion_banks(common)
    bank=shared_bank(c)
    raw=next(bytes(v)for _,kind,v in amb_records(c.read('PAC/CMN/DR/DR_CMN.AMB'))if kind==5)
    common=stock_cam(raw)
    acquire,pose=actor_library(c,src,actions)
    models=scene_face.load_models(src/'tests/models.tsv',src/'build/data/faces.bin')
    with (src/'tests/drama_gate.tsv').open(encoding='ascii')as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    assert len(rows)==240
    lookup=[];views=[];actors=[];changes=[];ticks=[];codes=[]
    counts=Counter()
    log=io.StringIO()
    w=csv.writer(log,delimiter='\t',lineterminator='\n')
    w.writerow('index episode side id key ticks frames shots actors cast_by_role act_face nfaces start bytes'.split())
    if not check:out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('rb' if check else 'w+b') as f:
        def push(buf):
            if check:
                if f.read(len(buf))!=buf:raise ValueError(('MOT comparison at',f.tell()-len(buf)))
            else:f.write(buf)
        if check:f.seek(16+16*240)
        else:f.write(bytes(16+16*240))
        for i,code,episode,side,key in pieces(rows):
            codes.append(code)
            start=f.tell()
            if key is None:
                assert code//1000==601
                lookup.append((0,0,0,0));views.append(None);actors.append([]);ticks.append(0)
                w.writerow((i,episode,side,code,'-',0,0,0,0,'-','-',0,0,0))
                continue
            banks={16:bank}
            item,cams=open_plan(c,key,common,banks,mb)
            item.update(episode=episode,side=side)
            part=Segment(start)
            row,eye,cast,cls,offsets=render(img,acquire,pose,cams,key,item,part,banks)
            buf=part.getvalue()
            push(buf)
            assert np.isfinite(eye).all() and (eye[:,12]>0).all(),key
            end=f.tell()
            table,lines=scene_face.timeline(key,i,item,cast,cls,buf,[x-start for x in offsets],banks,actions,models,counts)
            part.close();del buf
            entry=[]
            n=len(changes)
            for role,used,intervals in table:
                entry.append((role,int(used),len(changes),len(changes)+len(intervals)))
                changes.extend(intervals)
            actors.append(entry);ticks.append(item['ticks'])
            lookup.append(row);views.append(eye)
            w.writerow((i,episode,side,code,key,item['ticks'],row[1],len(item['shots']),row[2],
                ' '.join('%s:%s%03d'%(s,a['code'],a['form']) for s,a in cast.items()),
                ','.join(str(a[1]) for a in entry),len(changes)-n,start,end-start))
        table=f.tell()
        cursor=table+len(views)*8
        for eye in views:
            if eye is None:
                push(bytes(8));continue
            push(struct.pack('<2I',cursor,len(eye)));cursor+=eye.nbytes
        for eye in views:
            if eye is not None:push(eye.tobytes())
        assert f.tell()==cursor and cursor<2**31
        assert not check or not f.read(1)
        f.seek(0);push(struct.pack('<4s3I',b'ZMV2',240,table,0))
        for row in lookup:push(struct.pack('<4I',*row))
    assert len(changes)<65536 and len(actors)==240 and max(ticks)<65536
    if check:assert log.getvalue()==report.read_text('ascii')
    else:report.write_text(log.getvalue(),encoding='ascii',newline='\n')
    def lit(x):
        return '{'+','.join(str(v) for v in x)+'}'
    with io.StringIO() as h:
        h.write('/* Generated by tools/pack_piece_movie.py. Zero-based pick and cast indices. */\n#ifndef BL_PIECE_CAST_H\n#define BL_PIECE_CAST_H\n')
        h.write('/* SPX role, needs face bank, first key, one past last key. 255 = no role. */\n')
        h.write('static const unsigned short pmActor[240][4][4]={\n')
        for r in actors:h.write(lit(lit(x)for x in r+[(255,0,0,0)]*(4-len(r)))+',\n')
        h.write('};\nstatic const unsigned short pmFace[][2]={\n')
        for r in changes:h.write(lit(r)+',\n')
        h.write('};\n')
        for typename,name,vals in [('unsigned short','pmTicks',ticks),('unsigned','pmCode',codes)]:
            h.write('static const '+typename+' '+name+'[240]={\n')
            for i in range(0,len(vals),12):h.write(','.join(map(str,vals[i:i+12]))+',\n')
            h.write('};\n')
        h.write('#endif\n')
        text=extend(src,img,c,rows,out,h.getvalue())
        if check:assert text==header.read_text('ascii')
        else:header.write_text(text,encoding='ascii',newline='\n')
    print('ZMV2 bytes',out.stat().st_size,'samples',sum(x[1] for x in lookup),dict(counts))
    if check:print('PIECE_MOTION_OK 234 SPX / 6 direct / 41 AME / 240 slots')


def signals(v,classes):
    import dialogue
    from dialogue import calls,END,GUARD
    wait=struct.unpack_from('<I',v,42)[0]-102
    body=list(calls(v,36,wait+36))
    t=0;events=[];active=False
    def visit(p,cmd,args):
        nonlocal t
        if cmd==wait and args:t+=args[0]
        elif cmd<wait:events.append((t,p,cmd,args))
    for p,op,args in body:
        if op==wait+0x2d4:active=True
        elif op==wait+0x2de:active=False
        elif active:
            if op>wait+0x600 and len(args)==7:
                lo=op+36;hi=v.index(END,lo)
                checks=[(g.end(),struct.unpack('<I',g[3])[0]+36,g[1][0],g[2][0])for g in GUARD.finditer(v,lo,hi)]
                for b,sub,z in calls(v,lo,hi,args):
                    guards=[(sl,val)for left,right,sl,val in checks if left<=b<right]
                    if any(0x44<=sl<=0x5c and args[(0x5c-sl)//4]!=val for sl,val in guards):continue
                    if any(sl==0x3c and z and z[0] in classes and classes[z[0]]!=val for sl,val in guards):continue
                    visit(b,sub,z)
            else:visit(p,op,args)
    return t,events

def insert_metadata(src,img,c,rows,mot):
    # The insert track hides all participants. 0x13D sets depth;
    # end is the end of the run with no visible actors (not AME life).
    alternate=[];bursts=[];usage=Counter()
    for i,code,episode,side,key in pieces(rows):
        if not key:
            alternate.append([0]*4)
            continue
        p,n,nr,stride=struct.unpack_from('<4I',mot,16+16*i)
        table=p
        codes=[]
        for actor in range(nr):
            aid,form,nv,nj=struct.unpack_from('<4I',mot,table)
            codes.append((aid,form))
            table+=16+48*nv
        actors=rows[i]
        alts=[0]*4
        if key in ('S03_104','S04_104'):
            # Both original auxiliary Saibamen have the second palette.
            assert codes==[(18,0)]
            alts[0]=1
        alternate.append(alts)
        positions=np.frombuffer(mot,dtype='<u4',offset=table,count=n)
        masks=mot[positions+16]
        assert masks.max()<(1<<nr) and masks.any()
        usage['frames']+=n;usage['noDraw']+=int((masks==0).sum())
        if not (masks==0).any():continue
        empty=np.flatnonzero(masks==0)
        first=int(empty[0]);last=int(empty[-1])+1
        assert last-first==len(empty)
        data=c.read('PAC/CMN/DR/'+key+'.AMB')
        off,size=struct.unpack_from('>2I',data,32)
        v=data[off:off+size]
        ticks,ev=signals(v,{})
        found=[(t,args)for t,pc,cmd,args in ev if cmd==0x105 and args[3]==6 and (t+1)//2==first]
        (begin,args),=found
        end=min(ticks,2*last)
        if any(t==end-1 and cmd==0x1a2 and a==[1,28] for t,p,cmd,a in ev):end-=1
        assert args[4] in (50,55,77) and (end+1)//2==last
        depth,=[a[1] for t,p,cmd,a in ev if cmd==0x13d and t==begin and a[0]==args[0]]
        bursts.append((i,begin,end,6,args[4],round(depth)))
        usage['AME%d'%args[4]]+=1
    assert len(bursts)==41
    print('piece inserts',dict(usage),flush=True)
    return alternate,bursts

def extend(src,img,c,rows,dest,head):
    data=np.memmap(dest,dtype='u1',mode='r')
    alt,bursts=insert_metadata(src,img,c,rows,data)
    def row(q):return '{'+','.join(str(v)for v in q)+'},\n'
    s=head.split('/* Alternate support')[0].removesuffix('#endif\n')
    s+='/* Alternate support palette before the first draw. */\nstatic const unsigned char pmAlt[240][4]={\n'
    s+=''.join(row(t) for t in alt)+'};\n'
    s+='/* ZMV2 index, begin tick, end tick exclusive, bank, AME, depth. */\nstatic const unsigned short pmBurst[][6]={\n'
    return s+''.join(row(t)for t in bursts)+'};\n#endif\n'


class Segment(io.BytesIO):
    """Absolute offsets like a ZMV2 file, buffering just a single slot."""
    def __init__(self,pos):
        super().__init__()
        self.base=pos
    def tell(self):
        return super().tell()+self.base
    def seek(self,offset,whence=0):
        return self.base+super().seek(offset-(self.base if whence==0 else 0),whence)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('cpk',type=Path)
    parser.add_argument('--base',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out',type=Path,default=Path('build/pieces/pieces.mot'))
    parser.add_argument('--header',type=Path,default=Path('vita/piece_cast.h'))
    parser.add_argument('--report',type=Path,default=Path('tests/piece_motion.tsv'))
    parser.add_argument('--check',action='store_true',help='Replay and compare each slot without writing')
    p=parser.parse_args()
    run(p.cpk,None,p.base,p.out,p.header,p.report,p.check)
