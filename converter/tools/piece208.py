"""Bake each PAL drama command at its actual 60 Hz script clock."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
from pathlib import Path
import struct,csv,io,sys,hashlib,argparse
from pack_piece_movie import (Cpk,amb_records,read_actions,motion_banks,shared_bank,
    stock_cam,pieces,actor_library,open_plan,Segment,render,MotionBank,np)
from shared_motion import _world
from drama_motion import track
ROOT=Path(__file__).resolve().parents[1]
def ray_data(banks,casts,actions,acquire,views):
    rig=acquire('PIC',0)[1]
    used=acquire('PIC',0)[2]
    h=[]
    for number,start,end in ((2343,0,170),(2344,170,262)):
        action=actions[number]
        clip=banks[action.bank].clip(action.motion)
        assert clip.frames==(85 if number==2343 else 91)
        world=_world(rig,clip,shared=False,interleave=number==2343)
        idx=rig.names.index('XPIC_NRA')
        aim=world[:,idx].copy()
        if number==2344:
            # At 7/4=400 the beam freezes its axis, not the camera.
            aim[61:]=aim[60]
            aim=np.concatenate((aim,aim[-1:]))
        m=views[start:end,:12].astype('f8').reshape(-1,3,4)@aim
        h.extend(np.column_stack((m[:,:,3],m[:,:,1]/np.linalg.norm(m[:,:,1],axis=1,keepdims=True))))
    return np.asarray(h,'<f4')

def convert(c,img,base,out,verify=False):
    common=c.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
    actions=read_actions(common,4)
    mb=motion_banks(common)
    bank=shared_bank(c)
    raw=next(bytes(v)for _,kind,v in amb_records(c.read('PAC/CMN/DR/DR_CMN.AMB'))if kind==5)
    common=stock_cam(raw,True)
    acquire,pose=actor_library(c,base,actions,True)
    with (base/'tests/drama_gate.tsv').open(encoding='ascii')as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    lookup=[];views=[];stats=[];rays=None
    assert len(rows)==240
    if not verify:out.parent.mkdir(exist_ok=True,parents=True)
    total=0
    with out.open('rb' if verify else 'w+b') as f:
        def push(buf):
            if verify: assert f.read(len(buf))==buf,('bank',f.tell())
            else:f.write(buf)
        if verify:f.seek(3856)
        else:f.write(bytes(3856))
        for i,code,ep,side,key in pieces(rows):
            if key is None:
                lookup.append((0,0,0,0));views.append(None);continue
            banks={16:bank}
            item,cams=open_plan(c,key,common,banks,mb,True)
            item.update(episode=ep,side=side)
            part=Segment(f.tell())
            row,eye,cast,cls,offs=render(img,acquire,pose,cams,key,item,part,banks,True)
            assert np.isfinite(eye).all() and (eye[:,12]>0).all() and row[1]==item['ticks']
            if i in (3,7):
                h=ray_data(banks,cast,actions,acquire,eye)
                if rays is None:rays=h
                else:assert np.array_equal(h,rays)
            start=f.tell();push(part.getvalue());part.close()
            lookup.append(row);views.append(eye);total+=len(offs)
            stats.append([i,key,ep,side,len(offs),len(set(offs)),len(set(offs[1::2])-set(offs[::2])),
                          sum(s['start']%2 for s in item['shots']),row[2],f.tell()-start])
        table=f.tell();cursor=table+len(views)*8
        for eye in views:
            if eye is None:push(bytes(8));continue
            push(struct.pack('<2I',cursor,len(eye)));cursor+=eye.nbytes
        for eye in views:
            if eye is not None:push(eye.tobytes())
        assert f.tell()==cursor and cursor<2**31
        if verify:assert not f.read(1)
        f.seek(0);push(struct.pack('<4s3I',b'ZM60',240,table,60))
        for row in lookup:push(struct.pack('<4I',*row))
    assert len(stats)==234 and total==95423 and len(rays)==262
    lines=['/* XPIC_NRA in S01_110 and S02_104. ZM60 camera space. */','static const float pmRays208[262][6]={']
    lines+=['{'+','.join('%.9ef'%x for x in row)+'},'for row in rays]
    lines+=['};','']
    report=['index\tkey\tepisode\tside\tticks\tpackets\todd_exclusive\todd_cuts\tactors\tbytes']
    report.extend('\t'.join(map(str,row))for row in stats)
    for name,val in [('vita/pm_pic208.h','\n'.join(lines)),('tests/pm60.tsv','\n'.join(report)+'\n')]:
        if verify:assert (base/name).read_text('ascii')==val,name
        else:(base/name).write_text(val,'ascii',newline='\n')
    print('ZM60',len(stats),total, sum(r[5]for r in stats),sum(r[6]for r in stats),sum(r[7]for r in stats),out.stat().st_size)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cpk',type=Path)
    p.add_argument('--out',type=Path,default=ROOT/'build/pieces/native208.mot')
    p.add_argument('--check',action='store_true')
    arg=p.parse_args()
    convert(Cpk(arg.cpk),None,ROOT,arg.out,arg.check)
