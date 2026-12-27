"""Convert the user's PAL animation tracks to a native contact-only pose bank.

Contact tracks use the bind distances for each form. Shared meshes also
carry the few additional display poses missing from the BL216 banks.
The two actors load just their own packed tracks before the round. Runtime uses
shortest-arc normalized interpolation and forward kinematics of the striking
chain. Physical BSK markers are expressed in the joint's local frame.
"""
from pathlib import Path
import argparse, csv, struct, hashlib, functools, os
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
from cpk import Cpk
import combo_motion as cm
from air227 import layers, overlay, secondary
from animation import _xyz_to_quat
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'build/bank/poses227.b27'
BONES=31
BASIC=list(range(20))+[23,24,25,26,34,35]+[96,97,104,105,110,270,275]+list(range(128,215))+list(range(256,265))+list(range(340,345))+list(range(350,355))+list(range(360,380))
SLOTS=2080
FIRST_AIM=2048
def records(name):
    with (ROOT/'tests'/name).open(encoding='utf8')as fd:
        return list(csv.DictReader(fd,delimiter='\t'))
def toshort(a,scale):
    z=np.rint(a*scale)
    if not np.isfinite(z).all() or abs(z).max()>32767:
        raise ValueError(f'joint outside fixed point range {z.min()} {z.max()}')
    return z.astype('<i2')
def slot_id(n):
    return n.split('_',1)[-1]
def skeleton(pack,actor,form):
    from mesh import read_skeleton
    rig = read_skeleton(pack.read(f'PAC/CMN/CH/{actor}/{actor}{form:03}.AMB'))
    labels={slot_id(s):i for i,s in enumerate(rig.names)}
    needs=set()
    for name in cm.JOINTS[:21]:
        j=labels[name]
        while j>0:
            needs.add(j)
            j=rig.parents[j]
    tags=sorted(needs)
    assert len(tags)<=BONES and labels['WAIST']==tags[0]
    assert np.abs(np.asarray(rig.scales)[tags]-1.).max()<.01
    names=[rig.names[j] for j in tags]
    parents=[tags.index(rig.parents[j]) if i else 0 for i,j in enumerate(tags)]
    assert all(p<j for j,p in enumerate(parents)if j)
    joints=[tags.index(labels[n])for n in cm.JOINTS[:21]]
    return (names,parents,joints,np.asarray(rig.translations)[tags].copy(),
            np.asarray(rig.rotations)[tags].copy())
def body_rows(actor,model,bank,common,acts,basics):
    for r in basics:
        if int(r['model'])!=model:continue
        k=int(r['bsk'])
        if k%512 not in BASIC:continue
        src=int(r['bank'])
        idx=int(r['amm'])
        yield k,src,idx,None
    for k in sorted(acts):
        act=acts[k]
        if k in (1500,2012):
            assert act.bank==0 and act.motion in (7237,7238)
            yield k,0,act.motion,act
            continue
        if not (1000<=k<1200 or 1512<=k<1712 or k in (1290,1802,1501,1502,2013,2014) or k in (1300,1360,1420,1812,1872,1932)
                or (1300<=k<1500 or 1812<=k<2012) and struct.unpack_from('>I',act.header,16)[0]&768):continue
        if act.bank!=2 or act.motion not in bank.entries:continue
        yield k,2,act.motion,act

def samples(clip,skel,shared):
    names,_,_,tr0,q0=skel
    mapping={n:i for i,n in enumerate(names)}
    if shared:
        code=names[0].split('_',1)[0]
        def index(n):return mapping.get(n.replace('GOK_',code+'_',1))
    else:index=mapping.get
    count=clip.frames
    keys=[];masks=[0,0]
    for typ,tracks in enumerate([clip.rotation_bones,clip.translation_bones]):
        result={}
        for i,name in enumerate(tracks):
            # NW and NH only supply launch points. These two leaf
            # markers never affect the fifteen body centres.
            if typ==0 and name.endswith(('_NW','_NH')):continue
            j=index(name)
            if j is None or typ==1 and j==0:continue
            if typ:
                values=toshort(clip.positions[:,i].astype(np.float64),128.)
                if not values.any():continue
                result[j]=np.pad(values,((0,0),(0,1)))
            else:
                q=_xyz_to_quat(clip.angles[:,i]).astype(np.float64)
                q/=np.linalg.norm(q,axis=1,keepdims=True)
                result[j]=toshort(q,32767.)
        for j in sorted(result):
            keys.append(result[j])
            masks[typ]|=1<<j
    assert keys and len(keys)<=2*BONES
    packed=np.stack(keys,axis=1).astype('<i2')
    assert packed.shape==(count,len(keys),4)
    return masks,count,len(keys),packed.tobytes()

def offsets(act):
    out=[]
    events=[] if act is None else list(cm.windows(act))
    if act is not None and act.slot in (1500,2012):
        hit,stop=act.events(1)
        assert hit.frame==10 and stop.frame>10
        events=[(hit,stop.frame)]
    for e,end in events:
        j=(e.words[1]>>8)&255
        data=struct.unpack('>3h',struct.pack('>2I',*e.words[2:])[:6])
        assert j<19 and len(out)<31
        out.append(struct.pack('<3hH',*data,j))
    return b''.join(out)

def generate(archive):
    pack=Cpk(archive)
    models=records('models.tsv')
    basics=records('basic.tsv')
    from stance227 import extend, EXTRA, encode
    assert len(models)==58
    expanded,basics=extend(pack,models,basics)
    stance_info=[(0,0,0,0,0,0)]*len(models)
    cmraw=pack.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    common=cm.MotionBank(cmraw,11)
    common_actions=cm.read_actions(cmraw,3)
    common_air=functools.lru_cache(None)(functools.partial(cm.MotionBank(cmraw,12).clip,contact_turns=True))
    lookup=functools.lru_cache(None)(functools.partial(common.clip,contact_turns=True))
    bank=bytearray(b'B27P'+struct.pack('<3I',1,len(models),BONES))
    rises=[None]*len(models)
    slots=[None]*len(models);hashes={};blocks=[];total=0
    aims=[];boundaries=[];stances=[list(range(11)) for _ in expanded]
    for idx,actor in enumerate(cm.ACTORS):
        raw=pack.read(f'PAC/CMN/CH/{actor}/{actor}M0.AMB')
        motions=cm.MotionBank(raw,cm.BODY_RECORD.get(actor,12))
        actions=cm.read_actions(raw)
        local=functools.lru_cache(None)(functools.partial(motions.clip,contact_turns=True))
        secondary_clip=layers(raw,actor,contact_turns=True)
        variants=[m for m in models if int(m['actor'])==idx]
        assert variants
        first_model=int(variants[0]['model'])
        sk=skeleton(pack,actor,0)
        names,parents,joints=sk[:3]
        blocks_data=bytearray(20*SLOTS)
        unique={};track_id={};positions={}
        def add(data):
            if data not in positions:
                assert len(blocks_data)%8==0
                positions[data]=len(blocks_data)
                blocks_data.extend(data)
            return positions[data]
        windows=0;free=FIRST_AIM;boundaries.append(len(aims))
        # A transformed fighter can share the skeleton while replacing
        # standing, defence, walking or the three dash phases. Keep
        # the logical BSK for gameplay, map only its pose stream. Each
        # alternate lives once in the unused 912..999 descriptor range.
        entries=list(body_rows(actor,first_model,motions,common,actions,basics))
        primary={s:(src,key)for s,src,key,_ in entries}
        assert not any(912<=s<1000 for s in primary)
        streams={}
        extra_actions={}
        for m0 in expanded:
            if int(m0['actor'])!=idx or int(m0['model'])==first_model:continue
            model=int(m0['model'])
            for slot,src,key,act in body_rows(actor,model,motions,common,actions,basics):
                if primary.get(slot)==(src,key):continue
                assert slot<11 and act is None,(actor,model,slot)
                signature=slot,src,key
                if signature not in streams:
                    alt=912+len(streams)
                    assert alt<1000
                    streams[signature]=alt
                    entries.append((alt,src,key,None))
                    prof=next(int(r['profile']) for r in basics if int(r['model'])==model and int(r['bsk'])==slot)
                    extra_actions[alt]=(common_actions if prof==3 else cm.read_actions(raw,prof))[slot]
                stances[model][slot]=streams[signature]
        logical={k:s[0]for s,k in streams.items()}
        for slot,src,key,act in entries:
            # Shared BSK actions use the neighbouring common AMM too.
            base_act=extra_actions.get(slot) or (actions if src else common_actions).get(logical.get(slot,slot))
            layer=secondary(act if act is not None else base_act)
            if (src,key,layer)not in unique:
                addon=secondary_clip(layer) if src else common_air(layer) if layer>=0 else None
                clip=overlay((local if src else lookup)(key),addon)
                masks,count,stride,data=samples(clip,sk,not src)
                unique[src,key,layer]=(add(data),*masks,count,stride)
            first,mask,tmask,n,stride=unique[src,key,layer]
            delta=offsets(act)
            marker=add(delta) if delta else 0
            windows+=len(delta)//8
            assert marker<1<<24 and 0<n<65536
            struct.pack_into('<4I2H',blocks_data,slot*20,first,mask,tmask,
                             marker|(len(delta)//8<<24),n,stride)
            flags=struct.unpack_from('>I',act.header,16)[0] if src and act is not None else 0
            if not (flags&768):
                continue
            # 821A69E4 uses the next motion clip, not a rotated muzzle.
            # Two optional tracks share the primary clip's time and rig.
            def track(index):
                c=overlay(local(index),secondary_clip(layer))
                j,=[i for i,nm in enumerate(c.translation_bones) if nm.endswith('_WAIST')]
                return c,c.positions[:,j].astype(np.float64)
            _,primary=track(key)
            extra=[slot,0,0]
            for direction,flag in ((1,256),(2,512)):
                if not flags&flag: continue
                assert free<SLOTS,(actor,slot)
                var,root=track(key+direction)
                assert var.frames==n,(actor,slot,n,var.frames)
                if (src,key+direction,layer)not in unique:
                    masks,count,stride,data=samples(var,sk,False)
                    unique[src,key+direction,layer]=(add(data),*masks,count,stride)
                first,mask,tmask,n0,stride=unique[src,key+direction,layer]
                # Signed displacement from the unmodified root.
                diff=toshort(root-primary,256.)
                base0=add(np.pad(diff,((0,0),(0,1))).astype('<i2').tobytes())
                struct.pack_into('<4I2H',blocks_data,free*20,first,mask,tmask,base0,n0,stride)
                extra[direction]=free
                free+=1
            aims.append(extra)
        for item in variants:
            model=int(item['model'])
            if model in EXTRA:
                data,meta=encode(pack,item,common)
                stance_info[model]=(add(data),*meta)
        assert len(blocks_data)<4*1024*1024
        base=len(bank);bank.extend(blocks_data)
        for m in variants:
            model,form=int(m['model']),int(m['code'])
            if form:sk0=skeleton(pack,actor,form)
            else:sk0=sk
            assert sk0[:3]==sk[:3]
            q0=sk0[4].astype(np.float32)
            x0=sk0[3].astype(np.float32)
            assert np.isfinite(q0).all() and np.isfinite(x0).all()
            # 8218BCC0, 8217F22C: collision pivot is the mean of
            # the four trunk Y lengths, relative to the waist bind.
            y=np.abs(np.asarray(sk0[3],np.float32)[list(joints),1])
            rises[model]=float((y[3]+y[2]+y[18]+y[1])*np.float32(.25)-y[0])
            assert 0.5<rises[model]<4.0,(actor,form,rises[model])
            # The PAL populates +18 on the first two hurtbox records at
            # 8217F22C only. Later Cell/Freeza records are separate and
            # retain the zero pivot (+E4 == +104), even after transform.
            if actor in ('BCCEL','BCFRZ') and form%10>=2:
                rises[model]=0.
            x0[0]=0
            bind=tuple(tuple(f'{n:.9e}f' for n in np.r_[r,v])for r,v in zip(q0,x0))
            block=(base,len(blocks_data),len(names),tuple(parents),tuple(joints),bind)
            if block not in hashes:
                hashes[block]=len(blocks)
                blocks.append(block)
            assert slots[model] is None
            slots[model]=hashes[block]
        print(actor, len(blocks_data),len(unique),windows,flush=True)
        total+=windows
        local.cache_clear()

    digest=hashlib.sha256(bank).hexdigest()
    print('B27P',len(bank),len(blocks),total,digest)
    return bytes(bank)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    OUT.parent.mkdir(exist_ok=True, parents=True)
    OUT.write_bytes(generate(args.archive))
