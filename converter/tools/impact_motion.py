"""Convert PAL paired BSK follow-ups to IMP1. See IMPACT.md for the binary layout."""
import os
for k in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[k]='1'
from pathlib import Path
import struct,csv,argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from combo_motion import layered,ground,ACTORS,BODY_RECORD,MotionBank,read_actions
from drama_motion import mesh,track,Cpk,np,amb_records,ROOT

TECH=[('TRX',1360),('TRX',1300),('18G',1360),('16G',1300),
      ('BDK',1360),('CEL',1300),('NAP',1300),('SBM',1360)]
NM,NC=58,6
HEADER=16+len(TECH)*2*NM*NC*8
def check(ok,why):
    if not ok:raise ValueError(why)
def index(t,s,k,m):
    return (((t*2+s)*NC+k)*NM+m)
def model_table(data):
    codes=[(i,0) for i in range(21)]+sorted(tuple(map(int,p.stem[4:].split('_'))) for p in data.glob('form*.bvg'))
    check(len(codes)==NM,len(codes))
    models=[]
    with (data/'combos.amv').open('rb') as f:
        magic,total,*offsets=struct.unpack('<4s59I',f.read(240))
        check((magic,total)==(b'AMV1',NM),magic)
        for i,(a,form) in enumerate(codes):
            f.seek(offsets[i])
            num,nv,nj,_,_,_=struct.unpack('<6I',f.read(24))
            check(num==i and 0<nv<=10000 and 0<nj<=192,(i,nv,nj))
            models.append((ACTORS[a][2:],form,nv,nj,offsets[i]+24))
    return models

def jobs(source):
    table={}
    with source.open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f,delimiter='\t'):
            t=TECH.index((r['actor'],int(r['bsk'])))
            role=int(r['role'])
            clip=sum(1 for q in table if q[:2]==(t,role))
            check(clip<NC,(t,role,clip))
            table[t,role,clip]=tuple(int(r[k])for k in ('frame','action','motion','frames'))
    for t in range(8):
        for role in (0,1):check(table[t,role,0][0]==0,(t,role))
    check(table[7,0,1][1]==1362 and table[7,1,1][1]==1366,'SBM')
    table[7,0,2]=table[7,0,1]  # 1362 attached to the larger 1366 target
    return table

def authored(pack,table,cache):
    original={}
    for code in dict.fromkeys(t[0] for t in TECH):
        path=f'PAC/CMN/CH/BC{code}/BC{code}'
        m0=(cache/(code+'_!M0.amb')).read_bytes() if cache else pack.read(path+'M0.AMB')
        m1=pack.read(path+'M1.AMB')
        source=MotionBank(m0,BODY_RECORD.get('BC'+code,12))
        actions=read_actions(m0,4)
        hands=[MotionBank(m1,i) for i in (0,1)]
        for (t,s,k),(start,slot,mid,n) in table.items():
            if TECH[t][0]!=code or (code,slot) in original:continue
            action=actions[slot]
            body=source.clip(action.motion)
            check(action.bank==2 and action.motion==mid and body.frames==n,(code,slot,n))
            original[code,slot]=layered(body,action,hands,n)
    return original

def skeleton(pack,data,model):
    code,form,nv,nj,off=model
    _,rig,used,skin=mesh(pack,code,form,data)
    check(len(skin)==nv and len(used)==nj,model)
    with (data/'combos.amv').open('rb') as f:
        f.seek(off)
        check(f.read(nv*48)==skin.tobytes(),('combo bind order',model))
    names={n.split('_',1)[-1]:i for i,n in enumerate(rig.names)}
    return (code,rig,used,skin,names)
def pose(sk,source,clip):
    code,rig,used,_,names=sk
    if code!=source:
        def rename(seq):return [n.replace(source+'_',code+'_',1) for n in seq]
        clip=replace(clip,rotation_bones=rename(clip.rotation_bones),
                     translation_bones=rename(clip.translation_bones))
    check(code+'_WAIST' in clip.rotation_bones and code+'_WAIST' in clip.translation_bones,(code,source,clip.index))
    return track(rig,used,clip,world_only=True)
def floor(sk,world):
    _,rig,used,skin,_=sk
    first=world[:1,used]@rig.inverse_bind[used]
    return float(ground(first,*(np.ascontiguousarray(skin[k]) for k in ('pos','joints','weights')))[0])

def setup(pack,data,models,table,bodies):
    norm={}
    cache={}
    def ref(code,form=0):
        if (code,form) not in cache:
            cache[code,form]=skeleton(pack,data,next(m for m in models if m[:2]==(code,form)))
        return cache[code,form]
    for t,(code,_) in enumerate(TECH):
        sk=ref(code)
        base=ref('GOK')
        def world(sk,role,clip):
            return pose(sk,code,bodies[code,table[t,role,clip][1]])
        # External link joints from SPX 0x21, resolved by 821A0CE0.
        for k in range(2):
            if t==7:
                victim=world(base,1,k)
                norm[t,k]=-victim[:,base[4]['NW'],:3,3].copy()
                norm[t,k][:,1]*=-1
            if t in (5,6):
                anchor=ref('CEL',2) if t==5 and k==1 else sk
                attacker=world(anchor,0,k)
                norm[t,k]=attacker[:,anchor[4]['NRA'],:3,3].copy()
        # SPX 0x1A flags 0x82 on BDK's second victim key and 0x12
        # on 16G's throw commit previous waist X/Z to the origin
        # (PAL 821A5C30, 821A5CB8). 16G has two possible first clips.
        if t in (3,4):
            for k in range(2 if t==3 else 1):
                prev=world(base,1,k)
                links(prev,base,t,1,k,table[t,1,k][1],norm)
                norm[t,10+k]=prev[-1,base[4]['WAIST'],:3,3].copy()
                norm[t,10+k][1]=0
        # Shared scene reference for all costumes and target sizes. Use
        # both base poses at tick 0, with one constant translation only.
        at=world(sk,0,0)
        vi=world(base,1,0)
        links(at,sk,t,0,0,table[t,0,0][1],norm)
        links(vi,base,t,1,0,table[t,1,0][1],norm)
        origin=at[0,sk[4]['WAIST'],:3,3].copy()
        origin[1]=min(floor(sk,at),floor(base,vi))
        norm[t,-1]=origin
        print(t,code,'origin',origin.tolist(),flush=True)
    return norm

def links(world,sk,t,s,k,slot,refs):
    names=sk[4]
    # SPX 0x11 sets the victim yaw relative to the attacker's +Z. Apply
    # one 180 degree Y rotation to position AND orientation where requested.
    if s and not (t in (5,6) or slot in (1304,1376)):
        world[:,:,0,:]*=-1
        world[:,:,2,:]*=-1
    if s and t==3 and slot!=1304:world[:,:,2,3]+=15
    if s and t==3 and slot==1304:world[:,:,:3,3]+=refs[t,10+(k&1)]
    if s and t==4 and slot==1374:world[:,:,2,3]+=.7
    if s and t==4 and slot==1375:world[:,:,:3,3]+=refs[t,10]
    if t in (5,6):
        pin='NECK' if t==5 else 'STOMACH'
        if not s:pin='NRA'
        ref=refs[t,k]
        n=min(len(world),len(ref),100 if t==6 else len(world))
        shift=ref[:n]-world[:n,names[pin],:3,3]
        world[:n,:,:3,3]+=shift[:,None]
        check(np.max(np.abs(world[:n,names[pin],:3,3]-ref[:n]))<.0001,'link')
        if n<len(world):world[n:,:,:3,3]+=shift[-1]
    if t==7:
        # SBM is attached to the target. For BRL use attacker index 2.
        ref=refs[t,(k if s else int(k==2))]
        shift=ref-world[:,names['NW'],:3,3]
        world[:,:,:3,3]+=shift[:,None]
        check(np.max(np.abs(world[:,names['NW'],:3,3]-ref))<.0001,'NW')

def plan(models,table):
    entries=[(0,0,0)]*(len(TECH)*2*NC*NM)
    pos=HEADER
    for m,(code,form,nv,nj,off) in enumerate(models):
        aliases={}
        for (t,s,k),(_,slot,mid,n) in table.items():
            if not s and TECH[t][0]!=code:continue
            sig=(t,s,slot,1 if (t==7 and not s and k==2) or (t==3 and s and slot==1304 and k&1) else 0)
            if sig not in aliases:
                aliases[sig]=(pos,n,nj)
                pos+=48*nj*n
            entries[index(t,s,k,m)]=aliases[sig]
    check(pos<2**31,pos)
    return entries,pos

def init(args):
    global conf
    archive,data,out,models,table,original,refs,entries=args
    conf=(Cpk(archive),data,out,models,table,original,refs,entries)

def produce(m):
    pack,data,out,models,table,bodies,refs,entries=conf
    sk=skeleton(pack,data,models[m])
    code,rig,used,_,labels=sk
    written=set();summary=[]
    with out.open('r+b') as f:
        for (t,s,k),(start,slot,mid,n) in table.items():
            pos,n1,nj=entries[index(t,s,k,m)]
            if not pos or pos in written:continue
            written.add(pos)
            original=TECH[t][0]
            clip=bodies[original,slot]
            world=pose(sk,original,clip)
            links(world,sk,t,s,k,slot,refs)
            origin=refs[t,-1]
            world[:,:,:3,3]-=origin
            mat=world[:,used]@rig.inverse_bind[used]
            check(mat.shape==(n,nj,4,4) and n==n1 and np.isfinite(mat).all(),(m,t,s,k))
            exact=mat[:,:,:3].transpose(0,1,3,2).astype('<f4')
            f.seek(pos)
            check(f.write(exact.tobytes())==n*nj*48,'short write')
            p=world[:,labels['WAIST'],:3,3]
            summary.append((m,t,s,k,slot,pos,n,nj,*p[0],*p[-1]))
    return summary

def run(args):
    models=model_table(args.data)
    table=jobs(args.tsv)
    entries,total=plan(models,table)
    print('IMP1 bytes',total,'rows',sum(x[0]>0 for x in entries),flush=True)
    pack=Cpk(args.archive)
    original=authored(pack,table,args.cache)
    refs=setup(pack,args.data,models,table,original)
    args.output.parent.mkdir(exist_ok=True,parents=True)
    tmp=args.output.with_suffix('.partial')
    with tmp.open('wb') as f:
        f.write(struct.pack('<4sIII',b'IMP1',NM,len(TECH),NC))
        for row in entries:f.write(struct.pack('<IHH',*row))
        check(f.tell()==HEADER,HEADER)
        f.truncate(total)
    conf=(args.archive,args.data,tmp,models,table,original,refs,entries)
    with ProcessPoolExecutor(max_workers=args.workers,initializer=init,initargs=(conf,)) as pool:
        result=[]
        for i,q in enumerate(pool.map(produce,range(NM))):
            result.extend(q)
            if i%5==4:print('models',i+1,flush=True)
    check(sum(n*nj*48 for m,t,s,k,slot,pos,n,nj,*_ in result)+HEADER==total,'coverage')
    with tmp.open('rb') as f:
        for m,t,s,k,slot,pos,n,nj,*_ in result:
            for a in (0,n//2,n-1):
                f.seek(pos+a*nj*48)
                arr=np.frombuffer(f.read(nj*48),'<f4').reshape(nj,4,3)
                check(np.isfinite(arr).all() and np.abs(arr[:,:3]).max()>.1,(m,t,s,k,a))
    with args.report.open('w',newline='',encoding='utf8') as f:
        wr=csv.writer(f,delimiter='\t')
        wr.writerow('model tech side clip bsk offset frames joints x0 y0 z0 x1 y1 z1'.split())
        wr.writerows(result)
    os.replace(tmp,args.output)
    print('PASS',len(result),'distinct trajectories',total,'bytes',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('archive',type=Path)
    ap.add_argument('--data',type=Path,default=ROOT/'build/data')
    ap.add_argument('--tsv',type=Path,default=ROOT/'tests/ultimate_motion.tsv')
    ap.add_argument('--output',type=Path,default=ROOT/'build/data/impact.amv')
    ap.add_argument('--report',type=Path,default=ROOT/'tests/impact.tsv')
    ap.add_argument('--cache',type=Path)
    ap.add_argument('--workers',type=int,default=3)
    run(ap.parse_args())
