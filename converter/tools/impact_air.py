"""Bake the alternate PAL BSK contact motions into a compact AIR1 bank."""
import os
for k in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[k]='1'
from pathlib import Path
import struct,csv,argparse,hashlib
from dataclasses import replace
from impact_motion import (TECH,NM,NC,jobs,model_table,authored,setup,links,pose,skeleton,
                           index,check,MotionBank,read_actions,amb_records,Cpk,np)
from pack_throws import clip_data,rig_record,pack_m
from ultimate_next import programs
from drama_shared import angles,screen
ROOT=Path(__file__).resolve().parents[1]
COUNT=len(TECH)*2*NC*NM
HEADER=16+4*(NM+COUNT)
u=struct.unpack_from

def aerial(source,table):
    with source.open(encoding='ascii') as fp:
        rows=list(csv.DictReader(fp,delimiter='\t'))
    out={}
    for key,(begin,slot,mid,n) in table.items():
        t,s,k=key
        code,main=TECH[t]
        r=next(r for r in rows if r['actor']==code and int(r['bsk'])==main and
               int(r['role'])==s and int(r['action'])==slot)
        check(int(r['air_action'])==slot+512, (code,slot))
        out[key]=(begin,slot+512,int(r['air_motion']),n)
    return out

def camera(pack,table,bodies,refs,models,data,out):
    dirs=[(0,0,0)]*8
    keys=[];rows=[]
    for t,k in [(2,0),(4,1)]:
        code=TECH[t][0]
        m0=pack.read(f'PAC/CMN/CH/BC{code}/BC{code}M0.AMB')
        script=next(bytes(b)for tag,kind,b in amb_records(m0)if b[:4]==b'#SPX' and tag==2)
        events=[(fr,v) for th,ip,pc,fr,op,v in programs(script,30) if op==0x93]
        start=events[0][0];length=int(events[0][1][6])
        check(events==[(start,[0,1,0,21,0,x,float(length)])for x in (22,24)],events)
        first,slot,mid,n=table[t,0,k]
        raw=bodies[code,slot]
        sk=skeleton(pack,data,next(m for m in models if m[:2]==(code,0)))
        check(first<=start and start+length<=first+n,(code,n))
        world=pose(sk,code,raw)
        rot=angles(replace(raw,rotation_bones=[x.replace('X'+code+'_','XGOK_') for x in raw.rotation_bones]))
        def vertex(node):
            name='X'+code+'_'+node
            check(name in raw.translation_bones,name)
            return world[:,sk[1].names.index(name),:3,3].astype('f8')-refs[t,-1]
        target=vertex('NCAMTARGET')
        dirs[t]=(start,length,len(keys))
        for eye_id,label in [(22,'NCAML'),(24,'NCAMR')]:
            eye=vertex(label)
            for tick in range(start,start+length):
                frame=tick-first
                pitch,roll=rot[frame,eye_id-21]
                view,lens=screen(eye[frame],target[frame],pitch,roll)
                centered=view@np.r_[target[frame],1.]
                check(np.isfinite(view).all() and np.isfinite(lens).all() and
                      max(np.abs(centered[:2]))<.0001 and centered[2]>.25 and
                      abs(np.linalg.det(view[:3,:3])+1)<1e-6 and
                      np.linalg.norm((view@np.r_[eye[frame],1.])[:3])<.0001,(code,frame))
                keys.append((view[:3].T.ravel(),lens))
                rows.append([t,code,tick,slot,frame,eye_id,*eye[frame],*target[frame]])
    check(len(keys)==320,len(keys))
    def fmt(a):return ','.join('%.9ef'%x for x in a.astype('f4'))
    with (out/'vita/impact_air_lens.h').open('w',encoding='ascii') as f:
        f.write('/* Generated with tools/impact_air.py; same SPX cuts as on the ground. */\n')
        f.write('static const BLImpactLens impact_air_keys[]={\n')
        f.writelines('    {{%s},{%s}},\n'%(fmt(v),fmt(l)) for v,l in keys)
        f.write('};\n')
    with (out/'tests/impact_air_lens.tsv').open('w',encoding='ascii',newline='') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow('tech actor tick bsk frame eye x y z tx ty tz'.split());w.writerows(rows)

def run(args):
    out=args.out;data=args.base/'build/data'
    source=args.base/'tests/ultimate_motion.tsv'
    for folder in ('build/data','tests','vita'):(out/folder).mkdir(parents=True,exist_ok=True)
    pack=Cpk(args.cpk)
    table=jobs(source);air=aerial(source,table)
    all_models=model_table(data)
    clips=authored(pack,air,None)
    # Spatial rules use the action number before the airborne +512 selector.
    bodies={(code,slot-512):v for (code,slot),v in clips.items()}
    refs=setup(pack,data,all_models,table,bodies)
    camera(pack,air,clips,refs,all_models,data,out)
    result=out/'build/data/impact_air.bin'
    with result.with_suffix('.partial').open('wb') as bank,(out/'tests/impact_air.tsv').open('w',encoding='ascii',newline='') as info:
        reference=args.reference.open('wb') if args.reference else None
        w=csv.writer(info,delimiter='\t',lineterminator='\n')
        w.writerow('model tech side clip bsk amm frames joints keys offset remap shift flip'.split())
        bank.write(bytes(HEADER))
        saved={}
        def add(blob):
            key=hashlib.sha256(blob).digest()
            if key not in saved:
                saved[key]=bank.tell()
                bank.write(blob)
                check(bank.tell()%4==0,'alignment')
            return saved[key]
        bodydata={}
        for (code,slot),clip in clips.items():
            local,names=clip_data(clip,code)
            check(len(local)<=512,(code,slot,len(local)))
            bodydata[code,slot]=(add(pack_m(local)),len(names),names)
        rigs=[];directory=[0]*COUNT
        for model,description in enumerate(all_models):
            sk=skeleton(pack,data,description)
            code,rig,used=sk[:3]
            record,bones=rig_record(rig,used,code)
            rigs.append(add(record))
            for (tech,role,k),(first,slot,mid,n) in air.items():
                actor=TECH[tech][0]
                if not role and code!=actor:continue
                clip=clips[actor,slot]
                raw,num,names=bodydata[actor,slot]
                mapping=add(np.array([names.get(x,0) for x in bones],'<u4').tobytes())
                flip=int(role and tech not in (5,6) and slot-512 not in (1304,1376))
                origin=refs[tech,-1]
                # Apply the same SPX world-space constraints to a zero
                # translation witness. This retains the exact translation
                # per model, frame and role without rebuilding it on Vita.
                if reference or tech in (3,4,5,6,7):
                    world=pose(sk,actor,clip)
                    extra=np.zeros((n,1,4,4),'f4')
                    world=np.concatenate((world,extra),axis=1)
                    links(world,sk,tech,role,k,slot-512,refs)
                    shift=world[:,-1,:3,3]
                else:shift=np.zeros((n,3),'f4')
                delta=add(shift.astype('<f4').tobytes()) if np.any(shift) else 0
                ix=index(tech,role,k,model)
                directory[ix]=add(struct.pack('<6I3f',raw,mapping,delta,n,num,flip,*origin))
                w.writerow((model,tech,role,k,slot,mid,n,len(used),num,raw,mapping,delta,flip))
                if reference:
                    world[:,:,:3,3]-=origin
                    ref=world[:,used]@rig.inverse_bind[used]
                    check(np.isfinite(ref).all(),ix)
                    reference.write(struct.pack('<3I',ix,n,len(used))+pack_m(ref))
            if model%5==4:print('models',model+1,flush=True)
        if reference:reference.close()
        size=bank.tell()
        check(size<0x10000000,size)
        bank.seek(0)
        bank.write(struct.pack('<4s3I',b'AIR1',size,NM,COUNT))
        bank.write(np.asarray(rigs+directory,dtype='<u4').tobytes())
        check(bank.tell()==HEADER,bank.tell())
    os.replace(result.with_suffix('.partial'),result)
    print('AIR1 bytes',size,'maps',sum(bool(v)for v in directory),'unique',len(set(directory))-1,
          'motions',len(clips),'distinct',len({q[0]for q in bodydata.values()}),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--base',type=Path,default=ROOT)
    p.add_argument('--out',type=Path,default=ROOT)
    p.add_argument('--reference',type=Path,help='Optional full FP32 reference for tests/impact_air.c')
    run(p.parse_args())
