"""SPX sky crossings: original BBCMN markers, EFC graphs and UBC3 tiles."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
from pathlib import Path
import argparse, csv, struct, hashlib
import numpy as np
from mesh import read_skeleton,amb_records
from floor204 import Cpk,STAGES,BLEND,child,nodes,surfaces,particle,node_tail,vec,literal,ubc,common,digest,read
from shared_motion import _world
from animation import MotionBank,read_actions
ROOT=Path(__file__).resolve().parents[1]
u=struct.unpack_from

def anchors(pack):
    bg=pack.read('PAC/CMN/BG/BBCMN/BBCMN.AMB')
    bank=MotionBank(next(x for _,_,x in amb_records(bg)))
    act=read_actions(pack.read('PAC/CMN/CH/BCCMN/BCCMN.AMB'),3)
    clips=[bank.clip(act[k].motion) for k in (2050,2054,2062)]
    out=[]
    with (ROOT/'tests/models.tsv').open(encoding='ascii')as f:
        for i,r in enumerate(csv.DictReader(f,delimiter='\t')):
            assert i==int(r['model'])
            code=r['name'];stem='PAC/CMN/CH/'+code+'/'+code+r['code']
            rig=read_skeleton(pack.read(stem+'.AMB'))
            # 11E initializes at one tick. 11F updates for 15, with 2062 held at 40.
            points=[]
            for clip,node,start,stop in zip(clips,('NW','NLA','NW'),(34,46,37),(35,47,41)):
                j=rig.names.index('X'+code[2:]+'_'+node)
                series=_world(rig,clip,interleave=True)[start:stop,j,:3,3]
                points.extend('{'+vec(pt)+'}' for pt in series)
            assert len(points)==6
            out.append('{'+','.join(points)+'}')
    assert len(out)==58
    return out

def compile_graph(pack):
    known=common(ROOT)
    keys=[];graphs=[];emit=[];tracks=[];layers=[];uv=[];ranges=[];sources={}
    refs=[];tiles=[];data=bytearray();new=set()
    spread=np.zeros(128,dtype=np.int32)
    for i in range(7):spread|=((np.arange(128,dtype=np.int32)>>i)&1)<<(2*i)
    order=spread[:,None]|(spread[None,:]<<1)
    def add(a,x):
        if x not in a:a.append(x)
        return a.index(x)
    def graph(blob):
        sha=digest(blob)
        if sha in sources:return sources[sha]
        nd={o:(k,fl,b) for o,k,n,fl,b in nodes(blob)}
        start=len(tracks);ids={};slot=[]
        for off,(kind,flags,b) in nd.items():
            parent=u('>I',b,28)[0]
            if 256<=kind<=259:
                assert not parent
                pos=u('>3f4x4f',b,32)
                ctl=u('>12f',b,64)+u('>f',b+b'\0'*4,112)
                assert ctl[8] in (.5,1.,2.,3.,10.)
                ids[off]=1+add(emit,'{%d,0x%x,{%s},{%s},{%s}}'%(kind,flags,vec(pos[:3]),vec(pos[3:]),vec(ctl)))
            elif kind in BLEND:
                delay=0.;acc=[0.]*3;radial=0
                if nd[parent][0] in BLEND:
                    k,_,p=nd[parent];delay=particle(k,p)[3]
                    parent=u('>I',p,28)[0]
                for k,_,field in nd.values():
                    if k<768 or u('>I',field,28)[0]!=off:continue
                    power=u('>f',field,48)[0]
                    if k==0x300:acc=[power*x for x in u('>3f',field,32)]
                    elif k==0x302:
                        assert power==20. and u('>3f',field,32)==(1.,0.,-1.)
                        radial=1
                    else:assert k==0x304 and power==0.
                mix,tex,color,life,d,size,total,frames=particle(kind,b)
                assert d==0 and mix==50 and u('>2f',b,80 if kind==515 else 64)==(0.,1.)
                if not flags&0x8000 or not frames:
                    box=u('>4f',b,BLEND[kind]+8) if flags&0x2000 else (0.,0.,1.,1.)
                    frames=((1.,*box),);total=1.
                first=len(keys)
                for ticks,*coords in frames:
                    assert 0<=min(coords)<=max(coords)<=1 and ticks>0
                    keys.append('{'+vec((*coords,ticks))+'}')
                colors=','.join('0x%08xu'%x for x in color)
                text='{%d,0x%x,%s,0x%xu,0x%x,%s,{%s},%d,%s,skyCell212+%d'%(
                    tex,mix,colors,flags,kind,vec((life,d)),vec(size),len(frames),literal(total),first)
                text+=node_tail(kind,b,5,(65535,65535,65535))
                ind=add(layers,text)
                tracks.append('{%d,0x%x,%d,%d,%d,%s,{%s},0.f}'%(
                    ids[parent],kind,ind,tex,radial,vec((delay,life)),vec(acc)))
                slot.append(tex)
            else:assert kind in (0x300,0x302,0x304)
        out=len(graphs),sorted(set(slot))
        sources[sha]=out
        graphs.append('{%d,%d}'%(start,len(slot)))
        return out
    for stage in STAGES:
        plane=np.zeros((128,128,16),'u1')
        loaded={};where=[]
        for phase in range(3):
            c=phase==1
            name=stage[:-1]+'C' if c else stage
            root='PAC/CMN/BG/'+name+'/'+name
            if phase!=2:
                bank=child(pack.read(root+'.AMB'),4)
                sp=list(surfaces(pack.read(root+'EFC.NUT')))
                if not c:ground=(bank,sp)
            else:bank,sp=ground
            g,tex=graph(child(bank,101 if phase==2 else 100))
            cells=[0]*10
            for n in tex:
                tile=sp[n];raw=ubc(tile);w,h=tile.width,tile.height
                k=(digest(raw),w,h)
                if k in known:rect=known[k]
                elif k in loaded:rect=loaded[k]
                else:
                    x,y={0:(0,384 if c else 256),1:(288 if c else 256,0),8:(0,0)}[n]
                    assert (w,h)=={0:(256,128),1:(32,32),8:(256,256)}[n]
                    plane[y//4:(y+h)//4,x//4:(x+w)//4]=np.frombuffer(raw,'u1').reshape(h//4,w//4,16)
                    rect=loaded[k]=(x,y,w,h,5)
                    new.add(k)
                cells[n]=add(uv,'{%d,%d,%d,%d,%d}'%rect)
            where.append('{%d,{%s}}'%(g,','.join(map(str,cells))))
        refs.append('{'+','.join(where)+'}')
        packed=np.zeros((128*128,16),'u1')
        packed[order]=plane
        for key,(x,y,w,h,_) in loaded.items():
            assert digest(read(packed[order],x,y,w,h).tobytes())==key[0]
        end=max(((int(order[(y+h)//4-1,(x+w)//4-1])+1)*16) for x,y,w,h,_ in loaded.values())
        ranges.append('{%d,%d}'%(16+len(data),end))
        data.extend(packed.tobytes()[:end])
    assert len(graphs)==8
    tag=int.from_bytes(hashlib.sha256(data).digest()[:4],'little')
    def array(t,name,x):return 'static const '+t+' '+name+'={\n'+''.join(s+',\n' for s in x)+'};'
    result=['/* PAL stage transitions. Generated by tools/sky_particles212.py. */',
            '#define SKY212_FX_TAG 0x%08xu'%tag,
            array('BLFxFrame','skyCell212[]',keys),array('BLFxNode','skyLayer212[]',layers),
            array('BLFxUV','skyTile212[]',uv),array('BlastEmitter','skySource212[]',emit),
            array('BlastTrack','skyTrack212[]',tracks),
            array('struct {unsigned short first,n;}','skyGroup212[]',graphs),
            array('struct {unsigned char graph,uv[10];}','skyZone212[13][3]',refs),
            array('unsigned','skyBytes212[13][2]',ranges),
            array('float','skyMarker212[58][6][3]',anchors(pack))]
    print('PAL',len(graphs),'graphs,',len(tracks),'tracks,',len(new),'private tiles,',16+len(data),'bytes.')
    return '\n'.join(result)+'\n',struct.pack('<4s3I',b'SFX2',tag,13,len(data))+data

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--out',type=Path,default=ROOT/'build/data/sky212.bin')
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    text,bank=compile_graph(Cpk(a.cpk))
    header=ROOT/'vita/sky_particles212.h'
    if a.check:
        assert header.read_text('ascii')==text and a.out.read_bytes()==bank
    else:
        header.write_bytes(text.encode('ascii'))
        a.out.write_bytes(bank)
