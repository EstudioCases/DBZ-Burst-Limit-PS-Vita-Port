"""Re-evaluate the PAL camera keys between consecutive ZMV2 samples."""
from scene_light import Cpk,amb_records,director,generate,ROOT
from pathlib import Path
import numpy as np
import sys,struct,json,re,collections

def main(cpk,pal,root):
    data=root/'build/data'
    zs=[np.memmap(data/f,dtype='u1',mode='r')for f in ('shared.mot','scenes.mot')]
    cameras=(data/'cameras.bin').read_bytes()
    archive=Cpk(cpk);img=None
    raw=next(bytes(b) for k,kind,b in amb_records(archive.read('PAC/CMN/DR/DR_CMN.AMB')) if kind==5)
    common,eyes=director(archive,raw,2)
    s=(root/'vita/scene_links.h').read_text('ascii')
    first=list(map(int,re.findall(r'\d+',s.split('blLinkStart[109]={')[1].split('}')[0])))
    links=list(map(int,re.findall(r'\{(\d+),\d+,\d+,\{',s)))
    assert len(links)==first[-1] and len(first)==109
    out=bytearray(struct.pack('<4sI',b'HCF1',108)+bytes(108*8))
    counts=collections.Counter()
    results=[]
    for key,scene in sorted(json.loads((root/'tests/dialogue.json').read_text('utf8')).items(),key=lambda x:(x[1]['episode'],x[1]['phase']=='post')):
        i=2*(scene['episode']-1)+(scene['phase']=='post')
        local=any(x['bank']!=16 for x in scene['motions'].values())
        src=zs[local]
        off,n=struct.unpack_from('<II',cameras,8+i*8)
        prev=np.frombuffer(cameras,'<f4',count=16*n,offset=off).reshape(n,16)
        chk=np.zeros_like(prev);mid=np.zeros_like(prev)
        generate(archive,img,i,key,scene,src,common,eyes,local,chk,mid)
        assert np.array_equal(prev,chk),(key,i,abs(prev-chk).max())
        pos,frames,actors,stride=struct.unpack_from('<4I',src,16+i*16)
        assert frames==n
        for j in range(actors):pos+=16+48*struct.unpack_from('<I',src,pos+8)[0]
        ofs=np.frombuffer(src,'<u4',n,pos)
        mask=src[ofs+16]
        safe=np.ones(n,dtype=bool)
        def cut(reason,ids):
            ids=np.unique(np.asarray(ids,dtype=int))
            ids=ids[(ids>=0)&(ids<n)]
            counts[reason]+=int(safe[ids].sum())
            safe[ids]=False
        cut('final',[n-1])
        cut('shot',[(s['start']+1)//2-1 for s in scene['shots']])
        cut('commands',[(q['at']+1)//2-1 for s in scene['shots'] for q in s['commands']+s['conditional'] if q['op'] in (16,17,26,68,497)])
        cut('links',[k-j for k in links[first[i]:first[i+1]] for j in (0,1)])
        cut('mask',np.nonzero(mask[:-1]!=mask[1:])[0])
        cut('no lens',np.nonzero((mid[:,12]<=0)|(prev[:,12]<=0))[0])
        cut('held',np.nonzero((ofs[:-1]==ofs[1:])&np.all(prev[1:]==prev[:-1],axis=1))[0])
        # Internal jumps, including relative NCAM changes not declared as
        # SPX shots. Never invent a dolly through a discontinuity.
        def eye(v):
            m=v[:,:12].reshape(-1,3,4)
            return -np.einsum('nji,nj->ni',m[:,:,:3],m[:,:,3])
        def bad(x,y):
            turn=(x[:,8:11]*y[:,8:11]).sum(1)
            roll=(x[:,4:7]*y[:,4:7]).sum(1)
            return (turn<.9)|(roll<.9)|(np.abs(x[:,12]-y[:,12])>.4*x[:,12])
        gap=np.linalg.norm(eye(prev[1:])-eye(prev[:-1]),axis=1)
        dev=np.linalg.norm(eye(mid[:-1])-(eye(prev[1:])+eye(prev[:-1]))*.5,axis=1)
        cut('jump',np.nonzero(bad(prev[:-1],prev[1:])|bad(prev[:-1],mid[:-1])|
                              bad(mid[:-1],prev[1:])|(dev>.05+.18*gap)|(gap>20))[0])
        mid[~safe]=0
        assert np.isfinite(mid).all()
        if safe.any():assert abs(np.linalg.det(mid[safe,:12].reshape(-1,3,4)[:,:,:3])+1).max()<.0001
        counts['half']+=int(safe.sum());counts['records']+=n
        struct.pack_into('<II',out,8+8*i,len(out),n)
        out.extend(mid.tobytes())
        results.append((i,key,n,int(safe.sum())))
        if i%10==0:print(i,counts,flush=True)
    assert len(results)==108 and counts['records']==110682
    print(counts,len(out))
    (data/'half.cam').write_bytes(out)
    (root/'tests/half_cam.tsv').write_text('scene\tkey\tframes\tmid\n'+''.join('%d\t%s\t%d\t%d\n'%r for r in results),'ascii')

if __name__=='__main__':main(Path(sys.argv[1]),None,ROOT)
