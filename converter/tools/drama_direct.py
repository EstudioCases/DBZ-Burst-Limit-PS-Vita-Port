"""Compile the local character banks using the same timed command interpreter."""
from drama_shared import ROOT,render,ACTORS,struct,functools,Cpk,mesh,Path,camera,amb_records,json,argparse
from animation import MotionBank

def run(archive,pal,dest,scene_file):
    script=json.loads(scene_file.read_text('utf8'))
    img=None
    c=Cpk(archive)
    from drama_motion import track
    @functools.lru_cache(maxsize=12)
    def acquire(code,form):
        file=ROOT/'build/data'/f'form{ACTORS.index("BC"+code)}_{form}.bvg'
        if form and not file.exists():raise ValueError((code,form))
        return mesh(c,code,form,ROOT/'build/data')
    lookup=[(0,0,0,0)]*108
    with dest.open('wb') as f:
        f.write(struct.pack('<4s3I',b'ZMV2',108,0,0)+bytes(16*108))
        for key,item in script.items():
            idx=2*(item['episode']-1)+(item['phase']=='post')
            if not any(x['bank']!=16 for x in item['motions'].values()):continue
            records=list(amb_records(c.read('PAC/CMN/DR/'+key+'.AMB')))
            cam=camera(next(bytes(raw) for _,kind,raw in records if kind==5))
            banks={k-1000:MotionBank(bytes(raw)) for k,kind,raw in records if kind==3}
            def pose(code,form,index,bank):
                aid,rig,used,skin=acquire(code,form)
                assert banks[bank].names[0][1:4]==code,(key,code,bank)
                return track(rig,used,banks[bank].clip(index)),None,None
            lookup[idx]=render(img,acquire,pose,cam,key,item,f,True)
            assert f.tell()<2**31
        f.seek(16)
        for ref in lookup:f.write(struct.pack('<4I',*ref))
    print(sum(x[0]!=0 for x in lookup),dest.stat().st_size)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('cpk',type=Path)
    ap.add_argument('--json',type=Path,default=ROOT/'tests/dialogue.json')
    ap.add_argument('--out',type=Path,default=ROOT/'build/data/scenes.mot')
    args=ap.parse_args()
    run(args.cpk,None,args.out,args.json)
