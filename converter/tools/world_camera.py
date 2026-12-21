"""Reconstruct the original PAL perspective tracks for the background."""
import argparse,json,struct
from pathlib import Path
from scene_light import Cpk,amb_records,director,generate,np,ROOT,require

def convert(cpk,pal,data,table):
    archive=Cpk(cpk)
    img=None
    script=json.loads(table.read_text('utf8'))
    raw=next(bytes(b) for k,kind,b in amb_records(archive.read('PAC/CMN/DR/DR_CMN.AMB')) if kind==5)
    common,eyes=director(archive,raw)
    sources=[np.memmap(data/f,'u1',mode='r') for f in ('shared.mot','scenes.mot')]
    out=bytearray(struct.pack('<4sI',b'CAM1',108)+bytes(108*8))
    done=set()
    samples=active=0
    for name,d in script.items():
        scene=2*(d['episode']-1)+(d['phase']=='post')
        require(scene not in done and 0<=scene<108,name)
        done.add(scene)
        local=any(x['bank']!=16 for x in d['motions'].values())
        source=sources[local]
        views=np.zeros(((d['ticks']+1)//2,16),'<f4')
        generate(archive,img,scene,name,d,source,common,eyes,local,views)
        pos,n,actors,stride=struct.unpack_from('<4I',source,16+16*scene)
        for i in range(actors):
            pos+=16+48*struct.unpack_from('<I',source,pos+8)[0]
        offsets=np.frombuffer(source,dtype='<u4',offset=pos,count=n)
        # Compare every matrix's projection with the ACTUAL animation stream.
        lens=np.stack([np.frombuffer(source,'<f4',count=4,offset=int(o)) for o in offsets])
        require(np.array_equal(views[:,12:],lens),(scene,name,np.where(views[:,12:]!=lens)))
        visible=lens[:,0]>0
        eye=views[visible,:12].reshape(-1,3,4)
        require(np.isfinite(views).all(),name)
        print(scene,name,len(views),sum(visible),np.round(eye[:,:,3].min(0),2),np.round(eye[:,:,3].max(0),2),flush=True)
        if len(eye):require(np.max(np.abs(np.linalg.det(eye[:,:,:3])+1))<.0005,(scene,'view'))
        struct.pack_into('<II',out,8+scene*8,len(out),n)
        out.extend(views.tobytes());samples+=n;active+=int(sum(visible))
    require(len(done)==108,len(done))
    dest=data/'cameras.bin'
    part=dest.with_suffix('.tmp')
    part.write_bytes(out);part.replace(dest)
    print('PAL',len(done),'scenes',samples,'samples',active,'projected',len(out),'bytes')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--data',type=Path,default=ROOT/'build/data')
    p.add_argument('--table',type=Path,default=ROOT/'tests/dialogue.json')
    a=p.parse_args()
    convert(a.cpk,None,a.data,a.table)
