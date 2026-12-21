"""Material y mallas de la carga PAL, desde la copia de LONG2DATA_EU."""
from pathlib import Path
import argparse
import hashlib
import numpy as np
from cpk import Cpk
from front import LANG
from mesh import read_nux
from ntxr import surfaces
from pack_select import place
from portraits import morton

ROOT = Path(__file__).resolve().parents[1]
HEAD = "/* PAL, generado por tools/vs_load.py. */\n"


def group_rows(c):
    b = c.read('PAC/CMN/CMN/LOADDAT.NUX')
    assert b[:4] == b'#NUX' and b[12:22] == b'DBball.nut'
    models = read_nux(b)
    assert [m.id for m in models] == [0,1,2,3,4,5,6,7,10]
    # Las siete instancias comparten la esfera. Las estrellas sí son distintas.
    ball = models[1].groups[1]
    for m in models[2:8]:
        other = m.groups[1]
        assert [x.raw for x in ball.materials] == [x.raw for x in other.materials]
        for field in ('positions','normals','uvs','colors','triangles'):
            assert np.array_equal(getattr(ball,field),getattr(other,field))
    groups = [*models[8].groups,models[0].groups[0],ball,
              *[m.groups[0] for m in models[1:8]]]
    assert [g.materials[0].flags for g in groups] == [
        0x180C0000,0x14000000,0x14000000,0x18012400,*([0x14004400]*7)]
    assert [tuple(x-0x10002600 for x in g.texture_ids) for g in groups] == [
        (5,5),(1,),(1,),(4,3),*([(2,)]*7)]
    assert [g.materials[0].cull for g in groups] == [2]*4+[0]*7
    textures = list(surfaces(b[int.from_bytes(b[4:8],'big'):]))
    assert [t.gid-0x10002600 for t in textures] == [1,3,2,4,5]
    return groups,textures


def texture_bytes(t):
    assert t.fmt in (0,2) and len(t.mips) == 1
    a = np.frombuffer(t.mips[0],np.uint8).reshape(t.height//4,t.width//4,-1)
    if t.fmt == 0:
        a = np.concatenate((a,a),axis=2)
        return np.frombuffer(morton(a),np.uint8).reshape(-1,16)[:,:8].copy().tobytes()
    return morton(a)


def fl(x):
    v = format(float(x),'.9g')
    return v+'f' if '.' in v or 'e' in v else v+'.0f'


def lines(a,n):
    return '\n'.join(','.join(map(str,a[i:i+n]))+',' for i in range(0,len(a),n))


def mesh_header(c):
    groups,tex = group_rows(c)
    raw = bytearray()
    textures = []
    for t in tex:
        assert len(raw) % 16 == 0 and t.width == t.height
        textures.append('{%d,%d,%d},'%(len(raw),t.width,int(t.fmt==0)))
        raw += texture_bytes(t)
    v,i,meta = [],[],[]
    for g in groups:
        meta.append('{%d,%d,%d,%d},'%(len(v),len(g.positions),len(i),g.triangles.size))
        assert np.all(g.triangles < len(g.positions))
        for p,n,uv,col in zip(g.positions,g.normals,g.uvs,g.colors):
            val = [*p,*n,*uv[0],*(uv[1] if len(uv)>1 else (0.,0.))]
            assert np.array_equal(np.float32(val),np.float32([float(fl(x)[:-1]) for x in val]))
            v.append('{'+','.join(map(fl,val))+',0x%08xu},'%int.from_bytes(col.tobytes(),'little'))
        i.extend(g.triangles.ravel().tolist())
    assert len(v)==927 and len(i)==4050 and len(raw)==52224
    return HEAD + """#ifndef BL_LOAD_MESH_H
#define BL_LOAD_MESH_H
typedef struct {float x,y,z,nx,ny,nz,u,v,s,t;unsigned rgba;} BLLoadVertex;
/* v e i en elementos, los indices son locales al inicio de cada malla.
   0 suelo, 1 borde, 2 sombra, 3 esfera, 4..10 estrellas (1..7). */
static const struct {unsigned v,n,i,count;} bl_load_mesh[11]={
""" + '\n'.join(meta) + """
};
static const BLLoadVertex bl_load_v[927]={
""" + '\n'.join(v) + """
};
static const unsigned short bl_load_i[4050]={
""" + lines(i,24) + """
};
/* Texturas cuadradas BC1/3 swizzled, offsets en bytes.
   0 blanco, 1 esfera, 2 estrella, 3 reflejo, 4 suelo. */
static const struct {unsigned offset,width,bc1;} bl_load_tex[5]={
""" + '\n'.join(textures) + """
};
static const unsigned char bl_load_bytes[52224]={
""" + lines(raw,32) + """
};
#endif
"""


def plate(c):
    assert list(LANG) == ['SP','UK','DU','FR','IT']
    images, keys, rows = [],{},[]
    for lang in LANG:
        row = []
        for bank,n in [('BUTRI_LOAD',7),('BUCPT_LOAD',1)]:
            textures = list(surfaces(c.read('PAC/'+lang+'/FIX/'+bank+'.NUT')))
            assert len(textures) == n
            for q in textures:
                assert q.fmt==2 and q.width%4==0 and q.height%4==0
                key = (q.width,q.height,q.mips[0])
                if key not in keys:
                    keys[key] = len(images)
                    images.append(q)
                row.append(keys[key])
        rows.append(row)
    assert len(images)==20
    # Centinela alrededor de cada celda para evitar contaminación entre sprites.
    boxes = place({i:(q.width+8,q.height+8) for i,q in enumerate(images)},2048,1024)
    rects = []
    atlas = np.zeros((256,512,16),np.uint8)
    for i,q in enumerate(images):
        x,y,w,h = boxes[i]
        assert (x|y|w|h)&3==0
        a = np.frombuffer(q.mips[0],np.uint8).reshape(q.height//4,q.width//4,16)
        atlas[y//4:(y+h)//4,x//4:(x+w)//4] = np.pad(a,((1,1),(1,1),(0,0)),mode='edge')
        rects.append((x+4,y+4,w-8,h-8))
    for (x,y,w,h),q in zip(rects,images):
        assert atlas[y//4:(y+h)//4,x//4:(x+w)//4].tobytes()==q.mips[0]
    table = '\n'.join('{'+','.join('{%d,%d,%d,%d}'%rects[i] for i in row)+'},' for row in rows)
    return HEAD+"""#ifndef BL_VS_LOAD_H
#define BL_VS_LOAD_H
/* versus200.pal BC3 2048x1024. 0..6 BUTRI_LOAD, 7 BUCPT_LOAD. */
typedef struct {unsigned short x,y,w,h;} BLVsCell;
static const BLVsCell bl_vs_cell[5][8]={
"""+table+"""
};
#endif
""",morton(atlas)


def verify_draw(c,path):
    import struct
    g,_=group_rows(c)
    lookup = {len(a.positions):i for i,a in enumerate(g)}
    done = set()
    with Path(path).open('rb') as f:
        while len(done)<len(g):
            header = f.read(184)
            if len(header)!=184:
                break
            tick,_,rc,vs,ps,_,attrs,n,ni,blend,tex,w,h,fmt = struct.unpack_from('<14I',header)
            if rc:
                continue
            if n not in lookup or len(g[lookup[n]].triangles)*3!=ni:
                f.seek(116*n+ni*2,1)
                continue
            a = np.frombuffer(f.read(116*n),'<f4').reshape(n,29)[:,9:]
            ix = np.frombuffer(f.read(ni*2),'<u2')
            k = lookup[n]
            if not np.array_equal(g[k].positions,a[:,:3]):
                continue
            assert np.array_equal(ix,g[k].triangles.ravel())
            assert np.array_equal(g[k].uv,a[:,8:10])
            assert np.array_equal(g[k].colors,np.rint(a[:,4:8]*255))
            if k==0:
                assert np.array_equal(g[k].uvs[:,1],a[:,12:14])
            if k==3:
                assert np.array_equal(g[k].normals,a[:,12:15])
            done.add(k)
    assert done==set(range(11)),done
    print('PAL capture matched 11 groups: 927 vertices, 4050 indices, RGBA, UV0/1 and ball normals')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cpk',type=Path)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--trace',type=Path,help='Optional PAL draw capture, format 2')
    args=parser.parse_args()
    c = Cpk(args.cpk)
    mesh = mesh_header(c)
    header,atlas = plate(c)
    if args.trace:
        verify_draw(c,args.trace)
    for name,payload in [('vita/load_mesh.h',mesh.encode('ascii')),
                         ('vita/vs_load.h',header.encode('ascii')),
                         ('build/data/versus200.pal',atlas)]:
        path=ROOT/name
        if args.check:
            old=path.read_bytes()
            if name.endswith('.h'):
                old=old.replace(b'\r\n',b'\n')
            if old!=payload:
                raise ValueError('Mismatch: '+name)
        else:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(payload)
        print(name,len(payload),hashlib.sha256(payload).hexdigest())


if __name__=='__main__':
    main()
