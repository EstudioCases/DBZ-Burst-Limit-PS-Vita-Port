"""PAL programmed ki captures. KTH1 stores local animation for the rigs in THR1."""
from pathlib import Path
import argparse, csv, hashlib, struct
from dataclasses import replace
from pack_throws import (Cpk, MotionBank, amb_records, read_actions, BODY_RECORD, JOINTS, FORK, calls, skeleton,
                         clip_data, pack_m, rig_record, track, layered, figures, ground, dump, group, floats, ints, fmt, check, np, u)
from pack_poses import PAL
from pack_throws import ACTORS
ROOT=Path(__file__).resolve().parents[1]
ROSTER=('BCPIC','BC18G','BCNAP')
def commands(spx,actor):
    # #BSK reaction (3,21) dispatches to each fighter's #SPX entry 21.
    start,base,count=u('>3I',spx,16);s=spx[base:]
    index=u('>'+str(count)+'I',spx,start)
    p=index[21]
    end=min(x for x in index if x>p)
    if actor=='BCNAP':
        _,p,args=next(calls(s,p,p+18))
        check(args==[1507],args)
        end=next(ip for ip,op,v in calls(s,p+40,p+2000) if op==0x129)
    ev=list(calls(s,p,end))
    forks=[int.from_bytes(w[1],'little') for w in FORK.finditer(s,p,end)]
    check(len(forks)==dict(BCPIC=3,BC18G=0,BCNAP=4)[actor],forks)
    # 0x67, 821b1020..64 tests C3C & 0x20000. Initial hits and the
    # remainder of the charged and uncharged routes are separate branches.
    if actor=='BC18G':
        check((0x56ef,0x67,[0]) in ev and (0x5802,0x10,[1,196608,0.,0.,.5]) in ev,actor)
        check((0x5827,0x11,[1,196608,180.]) in ev,actor)
        rows=[[],[]]
        for j,(b,e) in enumerate(((0x59d4,0x5b2a),(0x5875,0x59d4))):
            tick=0
            initial=next(v for ip,op,v in ev if ip==(0x572e if j else 0x574d) and op==0x205)
            rows[j].append((0,*initial[1:]))
            for ip,op,v in ev:
                if not b<=ip<e:continue
                if op==0:tick+=v[0]
                if op==0x205:rows[j].append((tick,*v[1:]))
        mode,push,rise=next(v[1:] for pc,op,v in ev if op==0x15)
        extension=next(v[0] for pc,op,v in ev if op==0 and pc>0x5b2a)
        check(([sum(r[-1] for r in a) for a in rows],tick,extension)==([450,675],162,33),rows)
        return rows,tick,tick+extension,mode,push,rise,rise,0,0
    # The script trigger sets the contact clock, separate from the body
    # animation. Track 4 changes only the latter.
    intervals=[list(calls(s,b,e)) for b,e in zip(forks,forks[1:]+[end])]
    hits=[];off=0;air=[];t=0
    link=next(v[1:4] for pc,op,v in intervals[2] if op==0x21)
    for pc,op,v in (intervals[0] if actor=='BCPIC' else intervals[2]):
        if op==0:t+=v[0]
        if op==0x205:hits.append((t,*v[1:]))
    t=0
    for pc,op,v in intervals[2]:
        if op==0:t+=v[0]
        if op==0x21 and v[1]==-1:off=t
        if op==0x15:air.append(v[1:])
    if actor=='BCPIC':
        check((off,t,link,hits)==(48,50,[11,0,10],[(26,64,114)]),hits)
        check([c[1] for c in intervals[1]][-4:]==[0x1a,0x28,0x29,0],actor)
    else:
        check((off,t,link,hits)==(145,145,[1,0,15],[(91,64,150),(112,64,150),(145,64,150)]),hits)
        check([v for p,op,v in intervals[2] if op==0x3c]==[[1]],actor)
        check(all(bytes([8,16,i,10,1,10,0,19]) in s[forks[2]:forks[3]] for i in [10,12,32,33,17,34,35,19]),actor)
    return [hits,hits],t,0,*air[0],air[-1][-1],link[2],link[0]

def samples(a,n):
    ev=[(e.frame,u('>f',struct.pack('>I',e.words[0]))[0]) for e in a.events(4)]
    out=[];cur=np.float32(0);rate=1.
    while cur<n:
        while ev and ev[0][0]<=int(cur):rate=ev.pop(0)[1]
        out.append(int(cur))
        if not rate:break
        cur=np.float32(cur+np.float32(rate))
        check(len(out)<240,a.slot)
    return out

def build(cpk,base,out,reference):
    models=list(csv.DictReader((base/'tests/models.tsv').open(),delimiter='\t'))
    check(len(models)==58,len(models))
    for q in ('tests','build/data','vita'):(out/q).mkdir(exist_ok=True,parents=True)
    rigs=[];names=[];indices=[]
    with (base/'build/data/combos.amv').open('rb') as amv,(base/'build/data/throws.bmv').open('rb') as old:
        magic,n,*offsets=u('<4s59I',amv.read(240));check((magic,n)==(b'AMV1',58),magic)
        head=old.read(1640);check(head[:4]==b'THR1',head[:4])
        for i,m in enumerate(models):
            actor=m['name'];stem=f'PAC/CMN/CH/{actor}/{actor}{m["code"]}'
            rig,used,bind=skeleton(cpk,stem,i,amv,offsets)
            data,ch=rig_record(rig,used,actor[2:])
            old.seek(u('<I',head,16+28*i)[0]);check(old.read(len(data))==data,(i,actor,'THR1 rig'))
            rigs.append((rig,used,bind));names.append(ch)
            labels=[x.split('_',1)[-1] for x in ch]
            indices.append([labels.index(k) for k in ('WAIST','STOMACH','LHANDROT','RHANDROT','NRA')])
    print('KTH1 verified 58 rigs and bind orders',flush=True)
    bank=bytearray(8+14*244);seen={}
    def append(raw):
        key=hashlib.sha256(raw).digest()
        if key in seen:return seen[key]
        off=seen[key]=len(bank)
        bank.extend(raw)
        return off
    rec=[];events=[];summary=[];spxrows=[];clips=[]
    truth=reference.open('wb') if reference else None
    for num,actor in enumerate(ROSTER):
        model=ACTORS.index(actor)
        src=f'PAC/CMN/CH/{actor}/{actor}'
        data=cpk.read(src+'M0.AMB')
        hand=cpk.read(src+'M1.AMB')
        body=MotionBank(data,BODY_RECORD.get(actor,12))
        hands=[MotionBank(hand,k) for k in range(2)]
        records={k:bytes(v) for k,_,v in amb_records(data) if k in (2,4)}
        b=records[4];ac=read_actions(b)
        for k in (1501,1502,2013,2014):
            cap=[]
            for e in ac[k].events(1):
                if not e.mode:continue
                profile=u('>4H',b,u('>I',b,28)[0]+160*e.words[0])
                if profile[2:]==(3,21):cap.append(e.frame)
            check(cap==[[36],[29],[31]][num],(actor,k,cap))
        hits,t,duration,mode,push,vy,airvy,handjoint,vjoint=commands(records[2],actor)
        for charged,row in enumerate(hits):
            for tick,flags,value in row:spxrows.append((actor,21,charged,tick,flags,value,t,mode,push,vy,airvy))
        events.append(group([group([ints(x) for x in row]) for row in hits]))
        info={}
        for air in range(2):
            for idx in range(2+(num==2)):
                slot=1507+idx+512*air
                a=ac[slot];check(a.bank==2,slot)
                raw=body.clip(a.motion)
                clip=layered(raw,a,hands,min(raw.frames,a.frame_limit or raw.frames))
                local,keys=clip_data(clip,actor[2:])
                maps=[]
                for nm in names:
                    mp=[keys.get(x,0) for x in nm]
                    maps.append(append(struct.pack('<%dI'%len(mp),*mp)))
                off=append(pack_m(local))
                bidx=len(rec);struct.pack_into('<61I',bank,8+244*bidx,clip.frames,len(keys),off,*maps)
                clock=samples(a,clip.frames)
                expression=figures(a)
                check(expression in ([],[(0,4)]),expression)
                face=4 if expression else 0
                rec.append(group([str(slot),str(face),str(len(clock)),ints(clock)]))
                summary.append((actor,slot,a.motion,clip.frames,len(clock),face,off))
                info[air,idx]=(clip,clock,bidx)
                if truth:
                    for m in ((model,) if idx==0 else (0,4,10,13,15,37,57)):
                        target=models[m]['name'][2:]
                        label=lambda ns:[x.replace(actor[2:]+'_',target+'_',1) for x in ns]
                        for step in (0,clip.frames//2,clip.frames-1):
                            c=replace(clip,rotation_bones=label(clip.rotation_bones),translation_bones=label(clip.translation_bones),
                              frames=1,positions=clip.positions[step:step+1],angles=clip.angles[step:step+1])
                            mat=track(rigs[m][0],rigs[m][1],c)
                            truth.write(struct.pack('<4I',m,bidx,step,len(mat[0]))+pack_m(mat))
        print(actor,hits,info[0,0][1][t],flush=True)
        for air in range(2):
            own,clock,ownIndex=info[air,0]
            r,used,bind=rigs[model]
            world=track(r,used,own,world_only=True)
            waist=world[:,indices[model][0],:3,3]
            origin=waist[0].copy()
            origin[1]=0. if air else ground(world[:1,used]@r.inverse_bind[used],*bind)[0]
            tail=clock[t]
            shift=waist[tail]-origin
            release=waist[tail]-waist[0]
            print(actor,air,'start',origin,'release',release)
            opp=[]
            for m,(v,joints,_) in enumerate(rigs):
                # SPX opcode 0x3c returns PAL actor id, not model or form.
                big=num==2 and not air and PAL.index(models[m]['name'][2:]) in (10,12,17,19)
                victim,vclock,bidx=info[air,1+big]
                end=min(t,len(vclock)-1)
                pin=47 if num==0 else (144 if num==2 else 0)
                ticks=[vclock[min(k,end)] for k in (pin,t)]
                label=lambda ns:[x.replace(actor[2:]+'_',models[m]['name'][2:]+'_',1) for x in ns]
                c=replace(victim,rotation_bones=label(victim.rotation_bones),translation_bones=label(victim.translation_bones),
                          frames=2,positions=victim.positions[ticks],angles=victim.angles[ticks])
                vworld=track(v,joints,c,world_only=True)
                root=vworld[1,indices[m][0],:3,3].copy()
                if num==1:
                    delta=np.array([0.,0.,.5]);root[[0,2]]*=-1
                else:
                    delta=world[clock[pin],indices[model][2 if num==0 else 4],:3,3]-origin-vworld[0,indices[m][3 if num==0 else 1],:3,3]
                standing=info[0,1][0]
                rest=standing.positions[0,standing.translation_bones.index(actor[2:]+'_WAIST'),1]
                pos=root+delta
                pos[1]-=rest
                opp.append(group([str(bidx),str(indices[m][3 if num==0 else 1]),floats(delta),floats(pos)]))
                if m in (0,15):print('target',m,'shift',delta,'relative',pos)
            clips.append(group([str(ownIndex),str(indices[model][2 if num==0 else 4]),str(t),str(duration or len(clock)),str(mode),
                str(len(hits[0])),fmt(push),fmt(airvy if air else vy),floats(origin),floats(release),group(opp)]))
    if truth:truth.close()
    check(len(rec)==14,len(rec))
    struct.pack_into('<4sI',bank,0,b'KTH1',len(bank))
    h='''/* PAL BSK 1507..1509, 2019..2021. Generated by tools/ki_throw.py. */
#ifndef BL_KI_THROW_H
#define BL_KI_THROW_H
typedef struct { unsigned short slot,face,n; unsigned char sample[240]; } KiThrowClock;
typedef struct { unsigned short clip,bone; float detach[3],pos[3]; } KiThrowTarget;
typedef struct {
    unsigned short clip,bone,release,duration,mode,hits;
    float push,rise,origin[3],delta[3];
    KiThrowTarget victim[58];
} KiThrowRoute;
static const KiThrowClock ki_throw_clock[14]={
'''+',\n'.join(rec)+'\n};\nstatic const KiThrowRoute ki_throw_route[6]={\n'+',\n'.join(clips)+'\n};\nstatic const unsigned short ki_throw_hits[3][2][10][3]={\n'+',\n'.join(events)+'\n};\n#endif\n'
    (out/'vita/ki_throw.h').write_text(h,encoding='ascii')
    (out/'build/data/ki_throw.bmv').write_bytes(bank)
    dump(out/'tests/ki_throw.tsv','actor slot motion frames ticks face offset',summary)
    dump(out/'tests/ki_throw_spx.tsv','actor spx charged tick flags damage release mode push ground air',spxrows)
    print('KTH1',len(bank),'bytes',hashlib.sha256(bank).hexdigest())
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--base',type=Path,default=ROOT)
    p.add_argument('--out',type=Path,default=ROOT)
    p.add_argument('--reference',type=Path)
    a=p.parse_args()
    build(Cpk(a.cpk),a.base,a.out,a.reference)
