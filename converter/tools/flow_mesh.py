"""Convert the #BND hulls from the PAL fighter AMB records to the AMV joint order."""
import argparse, csv, hashlib, struct
from pathlib import Path
import numpy as np
from cpk import Cpk
from mesh import read_skeleton,read_nux,bind_face
from mesh import amb_records
ROOT=Path(__file__).resolve().parents[1]
def need(ok,error):
    if not ok: raise ValueError(error)
def convert(root,cpk):
    with (root/'tests/models.tsv').open(encoding='utf8') as fp:
        rows=list(csv.DictReader(fp,delimiter='\t'))
    need(len(rows)==58,'models')
    # 58 absolute offsets + one end, then independent, padded records.
    raw=bytearray(struct.pack('<4sI59I',b'FBD1',58,*([0]*59)))
    stats=[];total=0;template=None
    with (root/'build/data/combos.amv').open('rb') as amv:
        sig,n,*offset=struct.unpack('<4s59I',amv.read(240))
        need(sig==b'AMV1' and n==58,sig)
        for i,row in enumerate(rows):
            name=row['name']+row['code']
            stem=f"PAC/CMN/CH/{row['name']}/{name}"
            amv.seek(offset[i])
            mid,nv,nj=struct.unpack('<3I',amv.read(12))
            need(mid==i==int(row['model']),name)
            amb=cpk.read(stem+'.AMB')
            bnd=bytes(list(amb_records(amb))[2][2])
            need(bnd[:4]==b'#BND' and struct.unpack_from('>I',bnd,4)[0]==len(bnd),name)
            need(struct.unpack_from('>H',bnd,10)[0]==1 and struct.unpack_from('>H',bnd,90)[0]==1,name)
            g,=read_nux(b'NDXR'+bnd[4:])[0].groups
            rig=read_skeleton(amb)
            body=bind_face(read_nux(cpk.read(stem+'.NUX')),rig,0)
            used=np.unique(np.concatenate([m.bones[m.weights!=0] for m in body]))
            need(len(used)==nj and nj<=192,(name,nj))
            need(np.all((g.weights==1).sum(axis=1)==1) and np.all(g.weights.sum(axis=1)==1),name)
            need(np.all((g.bones[:,0]==0xffffffff)==(g.weights[:,0]==0)),name)
            need(np.all(np.isfinite(g.positions)) and np.all(np.isfinite(g.normals)),name)
            ids=g.bones[:,0]
            bones,pick=np.unique(ids,return_inverse=True)
            joints=[];fallback=[]
            # Three #BND files keep an older numbering. Their strips and
            # per-vertex partitions are identical to the first anatomical rig.
            if i==0: template=(g.triangles.copy(),pick.copy(),[rig.names[int(j)].split('_',1)[1] for j in bones])
            if i in (2,7,57):
                need(np.array_equal(template[0],g.triangles) and np.array_equal(template[1],pick),name)
            for slot,j in enumerate(bones):
                if j==0xffffffff:
                    # 8210E308 stops at the first negative joint (four vertices).
                    joints.append(255)
                    continue
                k=int(j)
                if i in (2,7,57):
                    target=row['name'][2:]+'_'+template[2][slot]
                    k=rig.names.index(target)
                    if i==2 and target=='PIC_LARM1' and k not in used:
                        k=rig.names.index('PIC_LARMDIR')
                if name=='BCCEL000' and k in (118,136):
                    k={118:120,136:137}[k]
                    need(rig.names[k].endswith('TOEMIDDLE1'),name)
                need(k in used,(name,j,k,rig.names[k]))
                if j!=k:
                    fallback.append('%d>%d'%(j,k))
                    total+=int((ids==j).sum())
                joints.append(int(np.searchsorted(used,k)))
            need(0<len(bones)<=24 and len(ids)<=600 and g.triangles.size<=3000,name)
            # Original strips are expanded once with the same parity and
            # 0xffff restart rule as the static model converter.
            verts=np.empty(len(ids),dtype=[('p','<f4',3),('n','<f4',3),('slot','<u4')])
            verts['p']=g.positions
            verts['n']=g.normals
            verts['slot']=pick.ravel()
            struct.pack_into('<I',raw,8+4*i,len(raw))
            raw+=struct.pack('<4I24B',i,len(verts),g.triangles.size,len(joints),*(joints+[0]*(24-len(joints))))
            raw+=verts.tobytes()+g.triangles.astype('<u2').tobytes()
            raw+=b'\0'*(-len(raw)%4)
            stats.append((i,name,len(bnd),len(ids),g.triangles.size//3,len(bones),','.join(fallback),hashlib.sha256(bnd).hexdigest()))
    struct.pack_into('<I',raw,8+4*len(rows),len(raw))
    print('PAL #BND: %d hulls, %d vertices, %d triangles, %d vertices remapped, %d bytes'%(
          len(stats),sum(s[3] for s in stats),sum(s[4] for s in stats),total,len(raw)))
    print('FBD1',hashlib.sha256(raw).hexdigest())
    return bytes(raw),'model\tstem\tbytes\tnv\ttriangles\tjoints\tremap\tsha256\n'+''.join('\t'.join(map(str,s))+'\n' for s in stats)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--generate',action='store_true')
    a=p.parse_args()
    data,report=convert(a.root,Cpk(a.cpk))
    output=a.root/'build/data/flow.bnd'
    log=a.root/'tests/flow_mesh.tsv'
    if a.generate:
        if output.exists() and output.stat().st_nlink>1:raise FileExistsError('Refusing to overwrite shared bank')
        output.write_bytes(data)
        log.write_text(report,'utf8',newline='\n')
    need(output.read_bytes()==data and log.read_text('utf8')==report,'wrong motion bank')
if __name__=='__main__':main()
