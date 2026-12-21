"""Extract BCNAP010 scouter shell, lens and ear fit. No actor repacking."""
from pathlib import Path
import struct,sys
import numpy as np
from mesh import read_nux,read_skeleton
from ntxr import surfaces
from actor_mips import order
from cpk import Cpk
from drama_motion import mesh

ROOT=Path(__file__).resolve().parents[1]
def main(path):
    c=Cpk(path)
    stem='PAC/CMN/CH/BCNAP/BCNAP0'
    source=c.read(stem+'10.NUX')
    ref=read_nux(c.read(stem+'00.NUX'))[0].groups
    groups=read_nux(source)[0].groups
    rig=read_skeleton(c.read(stem+'00.AMB'))
    compact=mesh(c,'NAP',0,ROOT/'build/data')[2]
    assert rig.names[5].endswith('_HEAD') and compact[4]==5
    assert len(groups)==17 and len(ref)==15
    for i,g in enumerate(ref):
        h=groups[i+(i==14)]
        assert np.array_equal(h.triangles,g.triangles) and np.array_equal(h.bones,g.bones)
        if i!=11: assert np.max(np.abs(h.positions-g.positions))<.00001
    shell,lens=groups[14],groups[16]
    assert [g.materials[0].flags for g in [shell,lens]]==[0x16308800,0x16308801]
    assert [g.texture_ids for g in [shell,lens]]==[(0x10011004,0x10011001),(0x10011009,0x10011001)]
    for g in [shell,lens]:
        assert np.all(g.bones[g.weights>0]==5) and np.all(g.colors[:,3]==255)
        assert np.max(np.abs(g.weights.sum(axis=1)-1))<.00001
    items={s.gid:s for s in surfaces(source)}
    tex=items[shell.texture_ids[1]]
    assert tex.fmt==2 and tex.width==tex.height==512 and len(tex.mips)==3
    data=bytearray(struct.pack('<4s3I',b'NAP1',167,564,102))
    for k,data0 in enumerate(tex.mips):
        w=128>>k
        raw=np.frombuffer(data0,'u1').reshape(w,w,16)
        packed=np.empty((w*w,16),'u1')
        packed[order(w)]=raw
        assert np.array_equal(packed[order(w)],raw)
        data+=packed.tobytes()
    for g in [shell,lens]:
        ramp=np.asarray(items[g.texture_ids[0]].pixels().convert('RGBA'))
        assert ramp.shape==(256,256,4)
        data+=ramp[127:129].tobytes()
    assert len(data)==16+344064+4096
    pos=np.vstack([np.column_stack((g.positions,g.normals)) for g in (shell,lens)])
    uv=np.vstack([np.column_stack((g.uv,np.full(len(g.uv),z))) for g,z in [(shell,.25),(lens,.75)]])
    idx=np.concatenate([shell.triangles.ravel(),lens.triangles.ravel()+len(shell.positions)])
    assert len(shell.positions)==140 and pos.shape==(167,6) and uv.shape==(167,3)
    assert shell.triangles.size==564 and lens.triangles.size==102
    data+=pos.astype('<f4').tobytes()+uv.astype('<f4').tobytes()+idx.astype('<u2').tobytes()
    (ROOT/'build/data/nap.bin').write_bytes(data)
    g,h=groups[11],ref[11]
    offset=sum(len(x.positions)for x in ref[:11])
    ids=np.where((np.abs(g.positions-h.positions).max(1)>.0001)|(np.abs(g.normals-h.normals).max(1)>.001))[0]
    moved=np.where(np.abs(g.positions-h.positions).max(1)>.0001)[0]
    assert len(moved)==25 and np.all(g.bones[moved][g.weights[moved]>0]==5)
    assert np.array_equal(g.bones,h.bones) and np.allclose(g.weights,h.weights,atol=.00001)
    items=[]
    for j in ids:
        items.append('    {%d,{%s},{%s}},'%(j+offset,','.join('%.9ef'%x for x in g.positions[j]),','.join('%.9ef'%x for x in g.normals[j])))
    (ROOT/'vita/nap_ear.h').write_text('/* 25 ear vertices plus local normal corrections on the same material. */\nstatic const struct {unsigned id;float pos[3],normal[3];} napEar[]={\n'+'\n'.join(items)+'\n};\n','ascii')
    print('BCNAP010',len(data),'bytes. 3 UBC3 levels, 2 ramps. 167 vertices, shell 188 tris, lens 34 tris,',len(items),'position / normal corrections. Head 5 compact 4.')
if __name__=='__main__':main(Path(sys.argv[1]))
