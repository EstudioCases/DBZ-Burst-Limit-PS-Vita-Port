"""Native offline cut-in bank for the PAL duel and trial drama cards."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
import argparse, csv, io, re, struct
from collections import Counter
from pathlib import Path
import numpy as np
import pack_piece_movie as pm
from animation import _xyz_to_quat
from cpk import Cpk
from drama_motion import track
from shared_motion import camera_joints, effective_clips, size_class
from story import ACTORS
ROOT=Path(__file__).resolve().parents[1]
ROLES=(0,1,16)
MAX_NAMES=192
NONE=65535

class Raw:
    def __init__(self,src,cache=None):
        self.c=Cpk(src)
        self.entries=self.c.entries
        self.cache=cache
    def read(self,name):
        if not self.cache:
            return self.c.read(name)
        entry=self.entries[name]
        dest=self.cache/name
        if not dest.is_file() or dest.stat().st_size!=entry.size:
            data=self.c.read(name)
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(data)
        return dest.read_bytes()

def ids():
    rows=(ROOT/'vita/load_rows.h').read_text('utf8')
    codes=[int(x) for x in re.findall(r' \{(\d{6}),',rows)]
    assert len(set(codes))==len(codes)==99
    return codes+[109102,217103]

def scene_name(code):
    return 'SFCV'[code//100000-1]+f'{(code//1000)%100:02d}_{code%1000:03d}'

def canon(joint):
    prefix,sep,suffix=joint.partition('_')
    return ('X' if len(prefix)==4 else '')+sep+suffix if sep and len(prefix) in (3,4) else ''

def f4(x):
    assert np.isfinite(x).all()
    return np.asarray(x,'<f4').tobytes()

def norm(q):
    q=np.asarray(q,np.float64)
    return q/np.maximum(np.linalg.norm(q,axis=-1,keepdims=True),1.e-10)

def affine(rows):
    return np.asarray(rows)[...,:3,:4].swapaxes(-2,-1)

def catalog(root):
    with (root/'tests/models.tsv').open('r',encoding='utf8') as fp:
        return [(int(r['model']),int(r['actor']),int(r['code']),r['name'][2:5])
                for r in csv.DictReader(fp,delimiter='\t')]

def encode_clip(token,cl,action,names):
    n=2*cl.frames
    assert [(e.frame,e.words[0]) for e in action.events(4)]==[(0,1056964608)]
    # Exactly the same short-arc midpoint as shared_motion._world.
    qr=norm(_xyz_to_quat(cl.angles.reshape(-1,3)).reshape(cl.frames,-1,4))
    rot=np.repeat(qr,2,axis=0)
    dot=(qr[:-1]*qr[1:]).sum(axis=2,keepdims=True)
    rot[1:-1:2]=norm(qr[:-1]+np.where(dot<0,-1.,1.)*qr[1:])
    tr=np.repeat(cl.positions,2,axis=0)
    tr[1:-1:2]=.5*(tr[:-2:2]+tr[2::2])
    # Store angle terms, never interpolated view-space eye positions.
    from dataclasses import replace
    ang=pm.ds.angles(replace(cl,rotation_bones=[canon(b).replace('X_', 'XGOK_',1)
                                                for b in cl.rotation_bones]))
    ang=np.repeat(ang,2,axis=0)
    ang[1:-1:2]+=.5*((ang[2::2]-ang[:-2:2]+np.pi)%(2*np.pi)-np.pi)
    pitch=np.clip(ang[:,:,0],np.radians(5),np.radians(175))
    frame=np.zeros((n,16),'<f4')
    frame[:,0:12:3]=1./np.tan(.5*pitch)
    frame[:,1:12:3]=np.cos(ang[:,:,1])
    frame[:,2:12:3]=np.sin(ang[:,:,1])
    for event in action.events(6):
        channel,sel=event.words[:2]
        if channel>2:continue
        if sel==0xffffffff:sel=-1
        assert (channel==2 and 0<=sel<=15) or (channel<2 and -1<=sel<=6),(token,channel,sel)
        frame[event.frame*2:,12+channel]=sel
    table=np.full((MAX_NAMES,2),NONE,dtype='<u2')
    const=[];streams=[frame];fixed=stride=0
    stride=16
    for desc,q,v in ((cl.rotation_bones,0,rot),(cl.translation_bones,1,tr)):
        for i,joint in enumerate(desc):
            lab=canon(joint)
            idx=names.setdefault(lab,len(names))
            assert lab and idx<MAX_NAMES and table[idx,q]==NONE,(lab,idx,token)
            track_=v[:,i].astype('<f4')
            if np.all(track_==track_[0]):
                table[idx,q]=fixed
                fixed+=track_.shape[1]
                const.append(track_[0])
            else:
                table[idx,q]=0x8000|stride
                stride+=track_.shape[1]
                streams.append(track_)
    assert fixed<32767 and stride<32767
    body=f4(np.concatenate(const)) if const else b''
    return struct.pack('<4I',token,n,stride,fixed)+table.tobytes()+body+f4(np.column_stack(streams))

def hands(c,code,form,rig,used):
    raw=c.read(f'PAC/CMN/CH/BC{code}/BC{code}M1.AMB')
    seq=[]
    for h in range(2):
        bank=pm.MotionBank(raw,h)
        anchor=code+('_LHANDROT' if h==0 else '_RHANDROT')
        parent=list(used).index(rig.names.index(anchor))
        for sel in (0,1,2,4,5):
            cl=bank.clip(sel)
            assert not cl.positions.size and np.all(cl.angles==cl.angles[0])
            dst=[i for i,j in enumerate(used) if rig.names[j] in cl.rotation_bones]
            mat=track(rig,used,cl)[0]
            assert np.max(np.abs(mat[parent]-np.eye(4)))<1.e-4
            for i in dst:
                seq.append(struct.pack('<4B',h,sel,parent,i)+f4(affine(mat[i])))
    return b''.join(seq)

def encode_rig(c,root,row,faces,names):
    model,actor,form,code=row
    aid,rig,used,skin=pm.ds.mesh(c,code,form,root/'build/data')
    assert aid==actor and len(used)<=192 and len(rig.names)<=224
    cam=camera_joints(rig)
    face=faces['BC'+code+f'{form:03}']
    key=bytes(face.get(i,0) for i in range(16))
    count=len(rig.names)
    data=io.BytesIO()
    mapper={int(j):i for i,j in enumerate(used)}
    assert len(mapper)==len(used)
    for i,par in enumerate(rig.parents):
        assert -1<=par<i
        idx=names.get(canon(rig.names[i]),255)
        data.write(struct.pack('<4B',int(par)&255,idx,mapper.get(i,255),0))
        data.write(f4(norm(rig.rotations[i])))
        data.write(f4(rig.translations[i]))
        data.write(f4(rig.scales[i]))
    data.write(f4(affine(rig.inverse_bind[used])))
    digits=hands(c,code,form,rig,used)
    assert len(digits)%52==0
    return (struct.pack('<4I4B',model,count,len(used),len(digits)//52,*cam)+key+
            data.getvalue()+digits)


def actors(seq):
    return sorted({q['args'][0] for shot in seq['shots']
                  for q in shot['commands']+shot['conditional']
                  if q['op']==26 and None not in q['args']})

def key_track(seq,cams,motions):
    roles=actors(seq)
    assert 0<len(roles)<=2 and set(roles)<=set(ROLES)
    ticks=seq['ticks'];assert 0<ticks<65536
    transforms={};views={};by_actor={};lenses=[];last=None
    for shot in seq['shots']:
        last=shot['camera'] or last
        for now in range(shot['start'],shot['end']):
            assert len(lenses)==now
            if last and len(last)==3:
                vs,ls=cams[last[0]][last[1]]
                j=min(len(vs)-1,now-shot['start'])
                data=f4(np.r_[vs[j,:3,:4].ravel(),ls[j]])
                lenses.append(0x80000000|views.setdefault(data,len(views)))
            elif last:
                assert len(last)>=7 and last[2]==last[4] and last[3]==21
                assert last[5] in (22,23,24)
                lenses.append(roles.index(last[2])*4+last[5]-21)
            else:
                lenses.append(0)
    # Commands at the same tick keep SPX call order. End-of-shot visibility
    # updates survive the cut. For each role only its own size is relevant.
    for role in roles:
        for cls in range(4):
            visible=True;p=(0,0,0);yaw=0;active=None
            since=0;loop=False;line=[]
            for shot in seq['shots']:
                cmd=[q for q in shot['commands'] if q['op'] in (16,17,68)]
                cmd+=effective_clips(shot,{r:cls for r in roles})
                cmd=sorted([q for q in cmd if q['args'][0]==role],key=lambda q:q['at'])
                ic=0
                for now in range(shot['start'],shot['end']):
                    while ic<len(cmd) and cmd[ic]['at']<=now:
                        q=cmd[ic];ic+=1;op=q['op'];args=q['args']
                        if op==16:p=args[2:5]
                        if op==17:yaw=args[2]
                        if op==68:visible=bool(args[1])
                        if op==26:
                            active=motions[args[2]]
                            since=q['at'];loop=bool(args[1]&8)
                    raw=f4(affine(pm.actor_transform(p,yaw)))
                    tr=transforms.setdefault(raw,len(transforms))
                    if active is not None:
                        slot,n=active
                        sample=(now-since)%n if loop else min(now-since,n-1)
                        assert 0<=sample<n<65536 and slot<255
                        line.append((slot,int(visible),sample,tr))
                    else:line.append((255,0,0,tr))
                for q in cmd[ic:]:
                    if q['op']==68 and q['at']<=shot['end']:visible=bool(q['args'][1])
            assert len(line)==ticks
            by_actor[role,cls]=line
    masks=[]
    for r in roles:
        for cls in range(4):
            for i,lc in enumerate(lenses):
                if lc<0x80000000 and (not lc or roles[lc//4]==r and by_actor[r,cls][i][0]==255):
                    masks.append(i)
    lead=0
    if masks:
        missing=sorted(set(masks))
        assert missing==list(range(missing[-1]+1)),(seq['ticks'],missing[:8])
        lead=missing[-1]+1
        assert all(not line[i][1] for line in by_actor.values() for i in missing)
    assert len(lenses)==ticks and len(transforms)<65536
    # Header with 8 offsets in byte units. Shared lines are stored once.
    data=io.BytesIO()
    data.write(struct.pack('<6I',ticks,len(roles),len(transforms),len(views),lead,
                           sum(r<<(8*i) for i,r in enumerate(roles))))
    data.write(bytes(32))
    data.write(b''.join(transforms));data.write(b''.join(views))
    data.write(np.asarray(lenses,'<u4').tobytes())
    offsets=[];written={}
    for line in by_actor.values():
        raw=b''.join(struct.pack('<BBHH',*rec) for rec in line)
        if raw not in written:
            written[raw]=data.tell()
            data.write(raw)
            if data.tell()%4:data.write(bytes(4-data.tell()%4))
        offsets.append(written[raw])
    data.seek(24)
    data.write(np.asarray(offsets,'<u4').tobytes())
    return data.getvalue()

def exit_record(c,key,ticks):
    raw=c.read('PAC/CMN/DR/'+key+'.AMB')
    off,n=struct.unpack_from('>2I',raw,32)
    length,cmd=pm.signals(raw[off:off+n],{})
    assert length==ticks
    face=0;pos={};yaw={};release={};hold=[0,0]
    for t,ip,op,args in cmd:
        if t!=length or op not in (16,17,19,21,22,25):continue
        k,*v=args
        assert k==0 or k==1
        if op==19:
            face|=1<<k
            continue
        assert v[0]==0
        if op==16:pos[k]=v[1:]
        if op==17:yaw[k]=v[1]
        if op in (21,22):release[k]=(op,v[1],v[2]*2)
        if op==25:hold[k]=v[1]
    assert face in (0,3) and not hold[0]
    assert not release or (1 in release and release.get(0,release[1])==release[1])
    z=height=0
    if pos:
        assert len(yaw)==len(pos)==2 and not face
        x,height,z=pos[0]
        assert x==0 and pos[1]==[0,0,-z]
        assert yaw==({0:180,1:0} if z>0 else {0:0,1:180})
    else:assert face and not yaw
    row=(face,z,height,hold[1],int(0 in release),*release.get(1,(0,0,0)))
    assert all(int(x)==x for x in row) and max(row)<1024
    return tuple(map(int,row))

def bank219(c,img,root):
    with (root/'tests/piece_motion.tsv').open('r',encoding='utf8') as fp:
        scene={int(r['id']):int(r['index']) for r in csv.DictReader(fp,delimiter='\t')}
    common=c.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    actions=pm.read_actions(common,4)
    mb=pm.motion_banks(common)
    shared=pm.shared_bank(c)
    raw=next(bytes(b)for _,kind,b in pm.amb_records(c.read('PAC/CMN/DR/DR_CMN.AMB'))if kind==5)
    common=pm.stock_cam(raw,True)
    clips={};picks={};names={};entries=[];exits=[]
    f=io.BytesIO()
    f.write(b'LCB1'+struct.pack('<3I',len(ids()),len(catalog(root)),60))
    def write_data(data):
        off=f.tell()
        assert off%4==0 and len(data)%4==0
        f.write(data)
        return off,len(data)
    extra=240
    for i,code in enumerate(ids()):
        key=scene_name(code)
        banks={16:shared}
        seq,cams=pm.open_plan(c,key,common,banks,mb,True)
        s={}
        for num,m in seq['motions'].items():
            slot=int(num)
            b=m['bank']
            token=(0 if b==16 else code,slot)
            if token not in clips:
                act=actions[slot];cl=banks[b].clip(act.motion)
                data=encode_clip(slot,cl,act,names)
                picks[token]=(len(clips),cl.frames*2)
                clips[token]=write_data(data)
            s[slot]=picks[token]
        off,size=write_data(key_track(seq,cams,s))
        exits.append(exit_record(c,key,seq['ticks']))
        entries.append((code,off,size,seq['ticks'],scene.get(code,255),scene.get(code,extra)))
        if code not in scene:extra+=1
    faces=pm.scene_face.load_models(root/'tests/models.tsv',root/'build/data/faces.bin')
    rigs=[]
    for row in catalog(root):
        assert len(rigs)==row[0]
        rigs.append(write_data(encode_rig(c,root,row,faces,names)))
    classes=[]
    for who in ACTORS:
        i=pm.ds.CODES.index(who)
        classes.append(tuple(size_class(img,i,state) for state in range(8)))
    assert len(entries)==101 and len(rigs)==58 and len(clips)==169 and len(names)==163
    assert sum(row[4]<240 for row in entries)==75 and extra==266
    def rows(name,seq):
        return 'static const '+name+'={\n'+''.join(
          '    {'+','.join(map(str,row))+'},\n'for row in seq)+'};\n'
    header=('/* Generated from the PAL cut-ins. tools/live_cards219.py */\n'
       '#ifndef BL_CARD_BANK219_H\n#define BL_CARD_BANK219_H\n'
       'typedef struct {unsigned offset,bytes;} LdSlice219;\n'
       'typedef struct {unsigned code,offset,bytes,ticks,story,index;} LdCard219;\n'
       'typedef struct {short face,z,y,hold,both,op,distance,angle2;} LdExit219;\n'
       f'#define LD_PACK219 {f.tell()}u\n'
       +rows('LdCard219 ldCard219[101]',entries)
       +rows('LdExit219 ldExit219[101]',exits)
       +rows('LdSlice219 ldMotion219[169]',clips.values())
       +rows('LdSlice219 ldRig219[58]',rigs)
       +rows('unsigned char ldSize219[21][8]',classes)
       +'#endif\n')
    print(f'{len(entries)} cards {sum(r[3] for r in entries)} ticks, '
          f'{len(clips)} clips, {len(names)} labels, {len(rigs)} rigs, {f.tell()} bytes')
    return header,f.getvalue()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cpk',type=Path)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--root',type=Path,default=ROOT)
    ns=parser.parse_args()
    head,raw=bank219(Raw(ns.cpk,ns.cache),None,ns.root)
    for path,b in ((ns.root/'vita/cards219.h',head.encode()),
                   (ns.root/'build/pieces/cards219.bin',raw)):
        if ns.check:
            assert path.read_bytes()==b,path
        else:
            assert not path.exists() or path.stat().st_nlink==1,path
            path.write_bytes(b)

if __name__=='__main__':main()
