"""Recover animated right/left eye offsets from supplied PAL AMM channels."""
from pathlib import Path
import argparse, csv, hashlib, re, struct
import numpy as np
from cpk import Cpk
from animation import MotionBank, read_actions
from shared_motion import shared_bank
from pack_fighters import BODY_RECORD
from faces import pack as skyline
from mesh import amb_records

ROOT=Path(__file__).resolve().parents[1]
def table(root,name):
    with (root/'tests'/name).open(encoding='ascii') as f:
        return list(csv.DictReader(f,delimiter='\t'))

def extract(bank,index):
    # 8211D510..D54C identifies REYE before LEYE, 8211B5B8 consumes
    # the binary turns X and Z in that order. Keep the two eyes independent.
    n,_,off=bank.entries[index]
    shifts=np.zeros((n,4),np.int32)
    for i,name in enumerate(bank.names):
        if not name.endswith(('_REYE','_LEYE')):continue
        side=int(name.endswith('_LEYE'))
        count,at=struct.unpack_from('>2I',bank.buf,off+8*i)
        for k in range(count):
            kind,wide,nkeys,fmt,times,data=struct.unpack_from('>4H2I',bank.buf,at+16*k)
            if kind:continue
            assert wide<2 and fmt<2 and nkeys
            key=np.frombuffer(bank.buf,'>u2' if wide else 'u1',nkeys,times)
            assert key[-1]<n and (key[:-1]<key[1:]).all()
            raw=np.frombuffer(bank.buf,'>i2',nkeys*3,data).reshape(-1,3)
            # 8211C388 truncates AMM time. 8211B1A8/B280 find the last
            # key at or before that sample. 8211C484 passes its raw Euler
            # words to 8211B5B8 BEFORE the quaternion mix at 8211C588.
            # Interpolation applies to the joint, not to the iris UV.
            lower=np.searchsorted(key,np.arange(n),side='right')-1
            assert key[0]==0 and lower.min()>=0 and lower.max()<nkeys
            for axis,col in enumerate((0,2)):
                vals=raw[:,col].astype(int)
                assert abs(vals).max()<16384,(index,name,col)
                shifts[:,side*2+axis]=vals[lower]
    return shifts

def load(root,archive):
    cpk=Cpk(archive)
    cmn=cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    dr=shared_bank(cpk)
    drama=read_actions(cmn,4)
    common=MotionBank(cmn,11)
    assert not extract(common,26).any()
    cache={}
    poses={}
    prev=None
    for r in table(root,'poses.tsv'):
        a=r['actor']
        b,m,slot=map(int,(r['bank'],r['amm'],r['bsk']))
        model=int(r['model'])
        if b==0:
            assert m==26
            continue
        assert b in (2,16)
        if b==2 and prev!=a:
            raw=cpk.read(f'PAC/CMN/CH/{a}/{a}M0.AMB')
            bank=MotionBank(raw,BODY_RECORD.get(a,12))
            prev=a
            profiles={k:read_actions(bytes(v)) for k,_,v in amb_records(raw) if bytes(v[:4])==b'#BSK'}
        key=(a if b==2 else 'DR',m)
        if key not in cache:cache[key]=extract(bank if b==2 else dr,m)
        gaze=cache[key][:int(r['count'])]
        assert len(gaze)==int(r['count'])
        if not gaze.any():continue
        face=np.zeros(len(gaze),int)
        act=drama[slot] if b==16 else profiles[int(r['profile'])][slot]
        assert act.motion==m
        for e in act.events(6):
            if e.words[0]==2:face[e.frame:]=0 if e.words[1]==0xffffffff else e.words[1]
        assert face.max()<=8
        poses[model,slot]=(gaze,face,key)
    return poses

def convert(root,out,poses,story):
    for sub in ('tests','build/data','vita'):(out/sub).mkdir(parents=True,exist_ok=True)
    data=bytearray((root/'build/data/materials.bin').read_bytes())
    header=(root/'vita/material_ranges.h').read_text('ascii')
    nv=int(re.search(r'MAT_UV_COUNT (\d+)',header)[1])
    old=struct.unpack_from('<I',data,4)[0]
    assert data[:4]==b'MAT1' and data[4:8]==hashlib.sha256(data[8:]).digest()[:4]
    assert f'0x{old:08X}u' in header and len(data)==8+12*nv+4194304
    uv=np.frombuffer(data,'<f4',count=nv*3,offset=8).reshape(nv,3)
    rows=table(root,'materials.tsv')
    corners={}; origin={}; bounds={}; targets=[]
    for r in rows:
        marker=int(r['marker'])
        if marker<12:continue
        assert marker in (12,13) and r['wrap']=='0'
        k=(int(r['originX']),int(r['originY']),int(r['size']))
        x,y,w=k
        assert x%4==y%4==w%4==0
        ref=(int(r['model']),int(r['expression']),marker-12)
        i=int(r['source']);n=int(r['count'])
        vv=uv[i:i+n,:2]
        src=vv.astype('f8')*2048-[x,y]
        assert origin.get(ref,k)==k
        origin[ref]=k
        targets.append((r,k,vv,src))
        lo,hi=bounds.get(ref,(src.min(0),src.max(0)))
        bounds[ref]=np.minimum(lo,src.min(0)),np.maximum(hi,src.max(0))
        l,h=corners.get(k,(np.zeros(2),np.full(2,w)))
        corners[k]=np.minimum(l,src.min(0)),np.maximum(h,src.max(0))
    stats=[0,0,0]
    from scene_gaze import schedule
    counts=[int(n) for n in re.findall(r'\{(\d+),\d+,\d+\}',header)]
    assert len(counts)==58*9
    schedule(story,bounds,counts,out)
    for (model,slot),(vals,face,_) in [*poses.items(),*story.items()]:
        stats[0]+=len(vals)
        for ex in np.unique(face):
            sub=vals[face==ex]
            for i in [0,1]:
                ref=(model,ex,i)
                if ref not in origin:continue
                k=origin[ref]
                w=k[2];l,h=bounds[ref]
                d=-sub[:,2*i:2*i+2]*3.6*w/65536.
                stats[1]+=int(np.any(d!=0,axis=1).sum())
                stats[2]+=int(np.any((l+d<0)|(h+d>w),axis=1).sum())
                lo,hi=corners[k]
                corners[k]=np.minimum(l+d.min(0),lo),np.maximum(h+d.max(0),hi)
    # Preserve the complete original BC1 blocks and a multi-texel guard,
    # repeating the corresponding edge as in Xenos WRAP.
    for pad in (4,3,2):
        rects={k:(*np.floor((a-pad)/4).astype(int),*np.ceil((b+pad)/4).astype(int)) for k,(a,b) in corners.items()}
        # Equal-height tiles may be reordered without changing a pixel.
        rng=np.random.default_rng(172)
        kk=list(rects)
        for attempt in range(256):
            where=skyline({k:rects[k] for k in kk},512,512)
            if where is not None:break
            rng.shuffle(kk)
        if where is not None:break
    print('BC1 texel guard:',pad)
    assert where is not None
    bits=np.arange(512,dtype=np.uint32)
    spread=sum(((bits>>i)&1)<<(2*i) for i in range(9))
    order=spread[:,None]|(spread[None,:]<<1)
    sw=np.frombuffer(data,'u1',count=2097152,offset=len(data)-2097152).reshape(-1,8)
    dest=np.zeros_like(sw);mapped={}
    for k,(x,y) in where.items():
        l,t,r,b=rects[k]
        ix,iy,w=(v//4 for v in k)
        image=sw[order[iy:iy+w,ix:ix+w]]
        slab=image[np.arange(t,b)[:,None]%w,np.arange(l,r)%w]
        dest[order[y:y+b-t,x:x+r-l]]=slab
        mapped[k]=(4*(x-l),4*(y-t))
    for k,(x,y) in where.items():
        l,t,r,b=rects[k]
        ix,iy,w=(v//4 for v in k)
        assert np.array_equal(dest[order[y:y+b-t,x:x+r-l]],
            sw[order[iy+np.arange(t,b)[:,None]%w,ix+np.arange(l,r)%w]])
    sw[:]=dest
    for r,k,vv,src in targets:
        xy=mapped[k]
        vv[:]=(src+xy)/2048
        assert np.max(abs(vv.astype('f8')*2048-xy-src))<.00013
        r['originX'],r['originY']=xy
    data[4:8]=hashlib.sha256(data[8:]).digest()[:4]
    tag=struct.unpack_from('<I',data,4)[0]
    header=header.replace(f'0x{old:08X}u',f'0x{tag:08X}u')
    (out/'vita/material_ranges.h').write_text(header,encoding='ascii')
    (out/'build/data/materials.bin').write_bytes(data)
    with (out/'tests/materials.tsv').open('w',newline='',encoding='ascii') as f:
        wr=csv.DictWriter(f,delimiter='\t',fieldnames=rows[0].keys())
        wr.writeheader();wr.writerows(rows)
    clips={};samples=[];refs=[];starts=[]
    for model in range(58):
        starts.append(len(refs))
        for (mid,slot),(vals,face,_) in sorted(poses.items()):
            if mid!=model:continue
            seq=tuple(tuple(int(v) for v in x) for x in np.column_stack((vals,face)))
            if seq not in clips:
                clips[seq]=len(samples)
                samples.extend(seq)
            refs.append((slot,clips[seq],len(seq)))
    starts.append(len(refs))
    assert len(samples)<65536
    with (out/'vita/gaze_keys.h').open('w',encoding='ascii') as f:
        f.write('/* Generated with tools/gaze.py from supplied PAL AMMs. */\n')
        f.write(f'#if MAT_GENERATION != 0x{tag:08X}u\n#error "Mismatched gaze atlas"\n#endif\n')
        f.write('static const unsigned short gaze_dir[59]={'+','.join(map(str,starts))+'};\n')
        f.write('static const struct {unsigned short bsk,first,count;} gaze_clip[]={\n')
        f.writelines('{%d,%d,%d},\n'%r for r in refs)
        f.write('};\nstatic const short gaze_data[][5]={\n')
        f.writelines('{%d,%d,%d,%d,%d},\n'%r for r in samples)
        f.write('};\n')
    print(f'{len(poses)} APV clips, {len(clips)} unique, {len(samples)} keys, {stats[0]} combined samples, {stats[1]} active eyes, {stats[2]} WRAP, {len(where)} BC1 sources, {len(data)} bytes tag={tag:08X}')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--base',type=Path,default=ROOT)
    p.add_argument('--out',type=Path,default=ROOT)
    a=p.parse_args()
    from scene_gaze import actors
    convert(a.base,a.out,load(a.base,a.cpk),actors(a.base,a.cpk,None,extract,table))
