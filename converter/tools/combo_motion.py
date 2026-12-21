"""Convert PAL BCM and BSK to native combat palettes, contacts and timing."""
from pathlib import Path
import os,struct,functools,csv,argparse,shutil
for key in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[key]='1'
from concurrent.futures import ProcessPoolExecutor,as_completed
from dataclasses import replace
from drama_motion import ROOT,track,mesh,Cpk,amb_records,np,ACTORS
from pack_fighters import BODY_RECORD,MotionBank,read_actions
from attacks import windows
from numba import njit
JOINTS="WAIST STOMACH NECK HEAD LLEG2 RLEG2 LFOOT RFOOT LARM2 RARM2 LHANDROT RHANDROT NLF NRF NLA NRA LARM1 RARM1 CHEST NW NH NCAMTARGET NCAML NCAMC NCAMR UTOOTH".split()
@njit(cache=True)
def ground(mats,xyz,joints,weights):
    result=np.empty(len(mats),np.float32)
    for t in range(len(mats)):
        low=100000.
        for i in range(len(xyz)):
            y=0.;w=0.
            for j in range(4):
                wt=weights[i,j]
                if not wt:continue
                q=mats[t,joints[i,j],1]
                y+=(xyz[i,0]*q[0]+xyz[i,1]*q[1]+xyz[i,2]*q[2]+q[3])*wt
                w+=wt
            low=min(low,y/w)
        result[t]=low
    return result

def layered(body,act,hands,n):
    # Apply the last active pose per hand using the original frame stamps.
    keys=[e for e in act.events(6) if e.words[0]<2]
    r=list(body.rotation_bones);p=list(body.translation_bones)
    data={name:body.angles[:n,i] for i,name in enumerate(r)}
    pos={name:body.positions[:n,i] for i,name in enumerate(p)}
    touched=set()
    for channel,bank in enumerate(hands):
        ks=[e for e in keys if e.words[0]==channel]
        for j,e in enumerate(ks):
            start=e.frame;end=min(n,ks[j+1].frame if j+1<len(ks) else n)
            idx=e.words[1]
            if start>=end or idx not in bank.entries:continue
            overlay=bank.clip(idx)
            take=np.minimum(np.arange(end-start),overlay.frames-1)
            for names,values,dct,seq in ((overlay.rotation_bones,overlay.angles,data,r),(overlay.translation_bones,overlay.positions,pos,p)):
                for col,name in enumerate(names):
                    if name not in dct:
                        seq.append(name);dct[name]=np.zeros((n,3),values.dtype)
                    elif name not in touched:dct[name]=dct[name].copy()
                    touched.add(name)
                    dct[name][start:end]=values[take,col]
    return replace(body,rotation_bones=r,angles=np.stack([data[k] for k in r],axis=1),translation_bones=p,positions=np.stack([pos[k] for k in p],axis=1) if p else body.positions[:n],frames=n)

def slots(raw,actions):
    bcm=next(b for key,_,b in amb_records(raw) if key==3)
    def walk(o):
        fields=struct.unpack_from('>4H2I8H8I',bcm,o)
        yield fields
        for child in struct.unpack_from('>'+str(fields[5]&65535)+'I',bcm,o+64):yield from walk(child)
    slots={}
    for q in walk(16):
        k,alt=q[10:12]
        if 1000<=k<1100 or k in (1100,1300,1360,1420):
            if k not in actions or actions[k].bank!=2:continue
            if alt not in actions or actions[alt].bank!=2:alt=k
            slots[k]=alt;slots.setdefault(alt,alt)
    for k in (1100,1300,1360,1420):
        if k in actions and actions[k].bank==2:slots.setdefault(k,k)
    return slots

DTYPE=np.dtype([('step','<f4'),('x','<f4'),('y','<f4'),('radius','<f4'),('damage','<u2'),('window','u1'),('joint','u1')])
def make_model(pack,aid,form,id,bsk,moves,hands,bank,acts,temp,extra=None,targets=None):
    actor=ACTORS[aid];code=actor[2:]
    origins={}
    with (ROOT/'tests/projectiles.tsv').open(encoding='utf8') as fp:
        for shot in csv.DictReader(fp,delimiter='\t'):
            if shot['status']=='enabled' and shot['actor']==code:
                base=int(shot['bsk'])
                if extra and base not in moves:continue
                for ref in {base,moves[base]}:
                    origins.setdefault(ref,[]).append((int(shot['release']),int(shot['origin'])))
    if extra:origins.update(extra)
    _,rig,used,skin=mesh(pack,code,form,ROOT/'build/data')
    labels={nm.split('_',1)[-1]:i for i,nm in enumerate(rig.names)}
    count,profile=struct.unpack_from('>II',bsk,24)
    xyz=np.ascontiguousarray(skin['pos']);ids=np.ascontiguousarray(skin['joints']);weights=np.ascontiguousarray(skin['weights'])
    depth=[];sweeps=[]
    samples=[];info=[];tick=0;poses=0;reuse={};summary=[];missing=set()
    out=temp/f'{id}.moves'
    with out.open('wb') as file:
        file.write(struct.pack('<6I',id,len(skin),len(used),len(moves),0,0))
        file.write(skin.tobytes());file.write(bytes(16*len(moves)))
        for k,alt in sorted(moves.items()):
            act=acts[k];body=bank.clip(act.motion)
            n=min(act.frame_limit or body.frames,body.frames)
            assert n>0,(actor,k)
            sig=(act.motion,n,tuple((e.frame,*e.words[:2]) for e in act.events(6) if e.words[0]<2))
            if sig not in reuse:
                clip=layered(body,act,hands,n)
                world=track(rig,used,clip,world_only=True)
                mat=world[:,used]@rig.inverse_bind[used]
                root=world[:,labels['WAIST'],:3,3].copy()
                root[:,1]=ground(mat,xyz,ids,weights)
                mat[:,:,:3,3]-=root[:,None]
                assert np.isfinite(mat).all()
                file.write(mat[:,:,:3].transpose(0,1,3,2).astype('<f4').tobytes())
                selected={nm:world[:,i,:3,:] for nm,i in labels.items() if nm in JOINTS}
                reuse[sig]=(poses,root,{nm:data.copy() for nm,data in selected.items()})
                from body_joints import JOINTS as limbs
                centers=np.stack([selected[name][:,:,3]-root for name in limbs],axis=1)
                if targets is not None:targets.append(centers)
                depth.append(centers[:,:,(0,2)].astype('<f4'))
                poses+=n
            start,root,bones=reuse[sig]
            page=np.zeros(n,dtype=DTYPE)
            page['step'][1:]=np.diff(root[:,2])
            hands3=np.stack([bones[j][:,:,3] for j in ('RHANDROT','LHANDROT')],1)-root[:,None]
            best=hands3[np.arange(n),np.argmax(hands3[:,:,2],axis=1)]
            if k in (1100,1612):
                anchor=next((e.words[1] for e in act.events(7) if e.words[0]==0 and 0<=e.words[1]<5),None)
                if anchor is not None:
                    source=('NLA','NRA','NLF','NRF','HEAD')[anchor]
                    if source in bones:best=bones[source][:,:,3]-root
            if k in origins:
                lo=0
                for release,j in sorted(origins[k]):
                    upto=min(release+1,n)
                    if j==23:
                        anchor=.5*(bones['NLA'][:,:3,3]+bones['NRA'][:,:3,3])-root
                    else:anchor=bones[JOINTS[j]][:,:3,3]-root
                    best[lo:upto]=anchor[lo:upto];lo=upto
            page['x']=best[:,0]*.365+best[:,2]*.931
            page['y']=best[:,1]
            xz=np.zeros((n,3),dtype='<f4')
            xz[:,:2]=best[:,(0,2)]
            xz[1:,2]=np.diff(root[:,0])
            hits=list(windows(act))
            # Follow-up contacts with the 0x02 bit initiate a scripted
            # throw even without the bit used for a normal melee hit.
            if k in (1300,1360,1420,1812,1862,1872,1932,1501,1502,2013,2014) and not hits:
                for e in act.events(1):
                    if e.mode and e.words[0]>=200 and (e.words[1]>>16)&2:
                        finish=next(q.frame for q in act.events(1) if not q.mode and q.slot==e.slot and q.frame>=e.frame)
                        hits.append((e,finish))
            for num,(e,end) in enumerate(hits,1):
                begin=e.frame;end=min(end,n)
                if end<=begin:continue
                j=(e.words[1]>>8)&255
                radius=((e.words[1]&255) or 20)*.1
                offset=np.asarray(struct.unpack('>3h',struct.pack('>2I',*e.words[2:])[:6]))*.1
                assert j<len(JOINTS)
                name=JOINTS[j]
                if name not in bones:
                    missing.add(name)
                    name='RHANDROT' if j&1 else 'LHANDROT'
                joint=bones[name][begin:end]
                contact=joint[:,:,:3]@offset+joint[:,:,3]-root[begin:end]
                xz[begin:end,:2]=contact[:,(0,2)]
                hit=page[begin:end]
                damage=struct.unpack_from('>h',bsk,profile+160*e.words[0])[0]
                assert 0<=damage<65536 and e.words[0]<count
                hit['x']=contact[:,0]*.365+contact[:,2]*.931
                hit['y']=contact[:,1];hit['radius']=radius;hit['window']=num;hit['damage']=damage;hit['joint']=j
            info.append((k,alt,tick,start,n,len(hits)))
            summary.append((id,actor,form,k,alt,act.motion,n,len(hits),float(root[-1,2]-root[0,2])))
            sweeps.append(xz)
            samples.append(page);tick+=n
        page=np.concatenate(samples)
        assert np.isfinite(page['x']).all() and np.isfinite(page['y']).all()
        file.write(page.tobytes())
        file.seek(16);file.write(struct.pack('<2I',tick,poses))
        file.seek(24+len(skin)*48)
        for item in info:file.write(struct.pack('<HHIIHH',*item))
    with (temp/f'{id}.xz').open('wb') as side:
        np.concatenate(depth).tofile(side)
        np.concatenate(sweeps).tofile(side)
    print('model',id,actor,form,'actions',len(info),'samples',tick,'poses',poses,'missing',sorted(missing),flush=True)
    return summary

def actor_job(archive,aid,forms,temp):
    c=Cpk(archive);actor=ACTORS[aid]
    stem=f'PAC/CMN/CH/{actor}/{actor}'
    raw=c.read(stem+'M0.AMB');hand=c.read(stem+'M1.AMB')
    bank=MotionBank(raw,BODY_RECORD.get(actor,12))
    hands=[MotionBank(hand,i) for i in range(2)]
    for b in [bank,*hands]:b.clip=functools.lru_cache(maxsize=256)(b.clip)
    bsk=next(b for key,kind,b in amb_records(raw) if key==4)
    acts=read_actions(bsk);moves=slots(raw,acts)
    out=[]
    for mid,form in forms:
        fn=temp/f'{mid}.rows'
        if not fn.exists():
            result=make_model(c,aid,form,mid,bsk,moves,hands,bank,acts,temp)
            with fn.open('w',newline='') as f:csv.writer(f,delimiter='\t').writerows(result)
        out.append(mid)
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('archive',type=Path)
    parser.add_argument('--temp',type=Path,default=ROOT/'build/matrices')
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--only',type=int)
    parser.add_argument('--spatial-only',action='store_true')
    args=parser.parse_args();temp=args.temp;temp.mkdir(exist_ok=True,parents=True)
    models=[(i,0) for i in range(21)]+sorted(tuple(map(int,p.stem[4:].split('_'))) for p in (ROOT/'build/data').glob('form*.bvg'))
    assert len(models)==58
    jobs=[(i,[(j,k) for j,(a,k) in enumerate(models) if a==i]) for i in range(21) if args.only is None or i==args.only]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures=[pool.submit(actor_job,args.archive,i,forms,temp) for i,forms in jobs]
        for task in as_completed(futures):task.result()
    if args.only is not None or args.spatial_only:return
    with (ROOT/'build/data/combos.amv').open('wb') as f,(ROOT/'tests/combo_moves.tsv').open('wb') as ts:
        f.write(struct.pack('<4sI',b'AMV1',58)+bytes(58*4));offset=[]
        ts.write(b'model\tactor\tform\tbsk\taerial\tamm\tframes\thits\ttravel\n')
        for mid in range(58):
            offset.append(f.tell())
            with (temp/f'{mid}.moves').open('rb') as src:shutil.copyfileobj(src,f,1024*1024)
            ts.write((temp/f'{mid}.rows').read_bytes())
        assert f.tell()<2**31
        print('AMV1 bytes',f.tell());f.seek(8);f.write(struct.pack('<58I',*offset))
if __name__=='__main__':main()
