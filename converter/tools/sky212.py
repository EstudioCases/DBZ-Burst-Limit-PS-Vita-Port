"""Stock C maps. All meshes and BC textures from the PAL BG package."""
from world import ROOT,build,stages,Cpk,struct
from pathlib import Path
import argparse,hashlib
def run(pack,dest,check):
    blobs=[];meta=['stage\tname\tyaw\ttextures\tgroups\tcells\tvertices\ttriangles\tbytes\tsha256']
    for i,(name,yaw) in enumerate(stages):
        name=name[:-1]+'C'
        data=pack.read(f'PAC/CMN/BG/{name}/{name}.NUX')
        blob,row=build(i,data,sky=True)
        meta.append('\t'.join(map(str,(*row,hashlib.sha256(blob).hexdigest()))))
        blobs.append(blob);print(*row,flush=True)
    offsets=[64]
    for b in blobs: offsets.append(offsets[-1]+len(b))
    data=struct.pack('<4s15I',b'SKY1',13,*offsets)+b''.join(blobs)
    for f,body in ((dest,data),(ROOT/'tests/sky212.tsv',('\n'.join(meta)+'\n').encode('ascii'))):
        if check:assert f.read_bytes()==body
        else:f.write_bytes(body)
    print('SKY1',len(data),'bytes')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cpk',type=Path);p.add_argument('--check',action='store_true')
    p.add_argument('--out',type=Path,default=ROOT/'build/data/sky212.gxm')
    a=p.parse_args();run(Cpk(a.cpk),a.out,a.check)
