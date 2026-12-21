"""Convert authored PAL Ki motions into native skin palettes, collision and emitter tables."""
import argparse, csv, functools, hashlib, os, struct, tempfile
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from combo_motion import Cpk, MotionBank, BODY_RECORD, ACTORS, ROOT, amb_records, read_actions, make_model, np
from combos import NODE
from projectiles import profiles

def keys(raw):
    bcm=next(b for k,_,b in amb_records(raw) if k==3)
    def walk(off):
        x=NODE.unpack_from(bcm,off)
        yield x
        for child in struct.unpack_from('>%dI'%(x[5]&65535),bcm,off+64):
            yield from walk(child)
    return list(walk(16))[1:]

def slots(raw,acts):
    out={}
    for x in keys(raw):
        slot,air=x[10:12]
        if not(1100<=slot<1160 or slot in (1501,1502)):continue
        if slot not in acts or acts[slot].bank!=2:continue
        if air not in acts or acts[air].bank!=2:air=slot
        if out.setdefault(slot,air)!=air:raise ValueError((slot,air))
        out.setdefault(air,air)
    return dict(sorted(out.items()))

def origins(moves,acts,ast):
    out={}
    for k in moves:
        points={}
        for e in acts[k].events(7):
            kind,code=e.words[:2]
            if kind==0 and code<5:points[e.frame]=(14,15,12,13,3)[code]
            if kind==4:
                for p,params in ast:
                    if p[1]==code and p[0]!=4:points.setdefault(e.frame,params[0])
        out[k]=sorted(points.items())
    return out

def crush_slots(raw,acts,i):
    # The unmodified 0x88 aura attack shares neither the neutral Ki
    # nor the full-gauge ultimate. Nappa's ground slot is in AMV1.
    found=[x for x in keys(raw) if x[1]==136 and x[5]>>16==0x30b]
    assert len(found)==1
    key=found[0]
    lo,hi=key[10:12]
    assert (lo,hi)==(1092 if i==15 else 1160,1672)
    assert key[0]==0 and key[4]==128 and key[9]==0
    for k in (lo,hi):
        assert acts[k].bank==2
        assert [(e.frame,e.words[1]) for e in acts[k].events(7) if e.words[0]==4]==[(1,319)]
    return {lo:hi,hi:hi}

def actor_job(args):
    archive,i,models,tmp,*option=args
    crush=bool(option and option[0])
    c=Cpk(archive);actor=ACTORS[i];stem=f'PAC/CMN/CH/{actor}/{actor}'
    raw=c.read(stem+'M0.AMB');hand=c.read(stem+'M1.AMB')
    bank=MotionBank(raw,BODY_RECORD.get(actor,12))
    hands=[MotionBank(hand,j) for j in range(2)]
    for b in [bank,*hands]:b.clip=functools.lru_cache(maxsize=256)(b.clip)
    bsk=next(b for key,_,b in amb_records(raw) if key==4)
    acts=read_actions(bsk)
    if crush:
        moves=crush_slots(raw,acts,i)
        extra={k:[] for k in moves}
        (tmp/(actor+'M0.AMB')).write_bytes(raw)
    else:
        moves=slots(raw,acts)
        for k in ([1100,1612]+([1120,1121,1632,1633] if i==6 else [])):del moves[k]
        extra=origins(moves,acts,profiles(c,actor))
    for model,form in models:
        dst=tmp/f'{model}.kam'
        if dst.exists():continue
        centers=[]
        summary=make_model(c,i,form,model,bsk,moves,hands,bank,acts,tmp,extra=extra,targets=centers)
        data=(tmp/f'{model}.moves').read_bytes();xz=(tmp/f'{model}.xz').read_bytes()
        mid,nv,nj,count,samples,poses=struct.unpack_from('<6I',data)
        assert mid==model and count==len(moves) and count<80 and 0<poses<=samples<65536
        at=24+nv*48
        with (ROOT/'build/data/combos.amv').open('rb') as f:
            f.seek(8+4*model);base=struct.unpack('<I',f.read(4))[0];f.seek(base)
            ref=struct.unpack('<6I',f.read(24))
            assert ref[:3]==(model,nv,nj) and ref[3]+count+(4 if i==6 else 0)<=192
            assert data[24:at]==f.read(nv*48)
        labels=data[at:at+count*16];start=at+count*16;end=start+poses*nj*48
        assert len(data)==end+20*samples and len(xz)==120*poses+12*samples
        pts=np.concatenate(centers)
        receive=np.stack([pts[:,:,0]*.365+pts[:,:,2]*.931,pts[:,:,1]],axis=2).astype('<f4')
        assert np.isfinite(receive).all() and receive.shape==(poses,15,2)
        with (tmp/f'{model}.rows').open('w',newline='') as f:csv.writer(f,delimiter='\t').writerows(summary)
        with dst.with_suffix('.partial').open('wb') as f:
            f.write(struct.pack('<6I',mid,nv,nj,count,samples,poses))
            for part in (labels,data[end:],receive.tobytes(),xz,data[start:end]):f.write(part)
        dst.with_suffix('.partial').rename(dst)
    return i

def confirm_crush219(tmp,i,nv,nj,count,samples,poses):
    assert i==15 and count==2
    data=(tmp/f'{i}.moves').read_bytes()
    with (ROOT/'build/data/combos.amv').open('rb') as f:
        f.seek(8+4*i)
        at=struct.unpack('<I',f.read(4))[0]
        f.seek(at)
        model,n,j,m,s,p=struct.unpack('<6I',f.read(24))
        assert (model,n,j)==(i,nv,nj)
        f.seek(48*n,1)
        keys={q[0]:q[1:] for q in struct.iter_unpack('<HHIIHH',f.read(m*16))}
        body=f.tell()
        offset=24+nv*48
        p0=offset+16*count
        for slot,air,idx,pos,num,nHit in struct.iter_unpack('<HHIIHH',data[offset:p0]):
            other_air,base,first,length,hits=keys[slot]
            assert num==length and hits==nHit and other_air==air
            f.seek(body+48*j*first)
            assert f.read(48*j*num)==data[p0+48*j*pos:p0+48*j*(pos+num)]
            f.seek(body+48*j*p+20*base)
            assert f.read(20*num)==data[p0+48*j*poses+20*idx:p0+48*j*poses+20*(idx+num)]

def build(archive,tmp,workers,check,crush=False):
    models=[(i,0) for i in range(21)]+sorted(tuple(map(int,p.stem[4:].split('_'))) for p in (ROOT/'build/data').glob('form*.bvg'))
    assert len(models)==58
    stem='crush219' if crush else 'ki206'
    if crush:tmp=tmp/'crush219'
    tmp.mkdir(parents=True,exist_ok=True)
    jobs=[(archive,i,[(j,k) for j,(a,k) in enumerate(models) if a==i],tmp,crush)for i in range(21)]
    with ProcessPoolExecutor(max_workers=workers) as pool:list(pool.map(actor_job,jobs))
    offset=8+4*59;offsets=[offset];rows=[];table=[]
    for i in range(58):
        row=tmp/f'{i}.kam'
        with row.open('rb') as f:mid,nv,nj,count,samples,poses=struct.unpack('<6I',f.read(24))
        assert i==mid and row.stat().st_size==24+16*count+32*samples+(240+48*nj)*poses
        if crush and i==15:
            # Base Nappa already has both clips. Prove the full contacts,
            # and matrices against AMV1 before omitting them.
            confirm_crush219(tmp,i,nv,nj,count,samples,poses)
            offsets.append(offset)
            table.append((0,0,0))
            continue
        offset+=row.stat().st_size;offsets.append(offset)
        table.append((count,samples,poses))
        rows.extend((tmp/f'{i}.rows').read_text('ascii').splitlines())
    assert offset<2**31
    pre=struct.pack('<4s60I',b'KAM1',58,*offsets)
    h='/* KAM1, tools/pack_ki206.py */\nstatic const unsigned short ki206Size[58][3]={\n'
    h+=''.join('{%d,%d,%d},\n'%r for r in table)+'};\n'
    body='model\tactor\tform\tslot\tair\tmotion\tsamples\twindows\tadvance\n'+'\n'.join(rows)+'\n'
    for name,val in [(f'vita/{stem}_size.h',h.replace('ki206Size',stem+'Size')),(f'tests/{stem}_motion.tsv',body)]:
        path=ROOT/name
        if check:assert path.read_text('ascii')==val
        else:path.write_text(val,'ascii',newline='\n')
    path=ROOT/f'build/data/{stem}.amv'
    sha=hashlib.sha256()
    with path.open('rb' if check else 'xb') as f:
        def add(data):
            if check:assert f.read(len(data))==data
            else:f.write(data)
            sha.update(data)
        add(pre)
        for i in range(58):
            if table[i][0]:add((tmp/f'{i}.kam').read_bytes())
        assert f.tell()==offset
        if check:assert not f.read(1)
    print('KAM1',len(rows),'moves',sum(r[1] for r in table),'frames',sum(r[2] for r in table),'poses',offset,sha.hexdigest())
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path);p.add_argument('--temp',type=Path)
    p.add_argument('--workers',type=int,default=3);p.add_argument('--check',action='store_true')
    p.add_argument('--crush219',action='store_true',help='Only the missing PAL Mega-Crush animation bank')
    a=p.parse_args()
    if a.temp:
        a.temp.mkdir(parents=True,exist_ok=True)
        build(a.cpk,a.temp,a.workers,a.check,a.crush219)
    else:
        with tempfile.TemporaryDirectory() as name:build(a.cpk,Path(name),a.workers,a.check,a.crush219)
