"""Variantes de definitivos PAL. Paletas, centros y barridos para Arena 217."""
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
import argparse, csv, functools, hashlib, os, struct, tempfile

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'build/data/ult_motion217.amv'
# Nodo BCM y base AMV1 equivalente, si existe. La ranura aérea viene del BCM.
PATHS={'VGT':{1361:1360}, 'FRZ':{1361:1360}, 'CEL':{1303:0}, 'KLL':{1361:0},
       'BRL':{1361:0}, 'TSH':{1301:1300,1302:1300},
       'PIC':{1361:0}, 'YMC':{1301:0,1303:0}}
# Las dos raíces de Yamcha en AMV1 apuntan a la paleta terrestre también
# en el aire. Conservar su índice AMV y cambiar únicamente la vista aérea.
REPLACE={'YMC':(1812,1872)}

def yamcha(raw,bank,act,moves):
    from animation import MotionBank, Track, Event
    legs=MotionBank(raw,13)
    clips={}
    actions=act.copy()
    for slot in moves:
        a=act[slot]
        body=bank.clip(a.motion)
        key=a.extra_motions[2]
        if key!=-1:
            # La pista auxiliar del M0 usa el prefijo del esqueleto común.
            # Aplicarla antes de calcular la jerarquía, los contactos y el
            # avance. El índice local evita que make_model fusione ambas poses.
            air=legs.clip(key)
            assert air.frames==body.frames and len(air.rotation_bones)==23
            assert air.translation_bones==['GOK_WAIST'] and key not in bank.entries
            def overlay(names,values,src_names,src):
                result=values.copy()
                for j,name in enumerate(src_names):
                    assert name.startswith('GOK_')
                    result[:,names.index('YMC_'+name[4:])]=src[:,j]
                return result
            body=replace(body,index=key,
                         angles=overlay(body.rotation_bones,body.angles,air.rotation_bones,air.angles),
                         positions=overlay(body.translation_bones,body.positions,air.translation_bones,air.positions))
            a=replace(a,motion=key)
        if slot not in REPLACE['YMC']:
            # Los BSK nuevos arrancan con selector izquierdo cero y el
            # derecho en 6. El banco battle_hands solo cubre las raíces.
            assert [(e.frame,*e.words[:2]) for e in a.events(6)]==[(0,1,6)]
            left=Track(6,(Event(0,0,2,(0,0,0,0)),))
            a=replace(a,tracks=(left,)+a.tracks)
        actions[slot]=a
        clips[a.motion]=body
    assert len(clips)==len(moves)
    return SimpleNamespace(clip=clips.__getitem__),actions

def source(cp,actor):
    from combo_motion import MotionBank, BODY_RECORD, amb_records, read_actions
    from pack_ki206 import keys, origins
    from projectiles import profiles
    code=actor[2:]
    stem=f'PAC/CMN/CH/{actor}/{actor}'
    raw=cp.read(stem+'M0.AMB')
    hand=cp.read(stem+'M1.AMB')
    bank=MotionBank(raw,BODY_RECORD.get(actor,12))
    hands=[MotionBank(hand,i) for i in range(2)]
    for b in [bank,*hands]:b.clip=functools.lru_cache(maxsize=32)(b.clip)
    bsk=next(b for key,_,b in amb_records(raw) if key==4)
    act=read_actions(bsk)
    # Las continuaciones de PIC y YMC tienen botón 8 y banderas cero.
    # 1302/1814 existe en el BSK de YMC pero no es un nodo de ese BCM.
    nodes=keys(raw)
    tree={q[10]:q[11] for q in nodes if q[4]&24 and q[10]>=1300}
    if code in ('PIC','YMC'):
        children={q[10]:q[11] for q in nodes if q[1]==8 and not q[4] and 1300<=q[10]<1420}
        assert children==({1361:1873} if code=='PIC' else {1301:1813,1303:1815})
        tree.update(children)
    assert sorted(set(tree)-{1300,1360,1420})==sorted(PATHS[code])
    moves={}; aliases={}
    for s,src in PATHS[code].items():
        air=tree[s];moves[s]=air;moves[air]=air
        aliases[s]=src;aliases[air]=tree[src] if src else 0
    for s in REPLACE.get(code,()):
        assert s in tree.values() and s not in moves
        moves[s]=s;aliases[s]=0
    if code=='PIC':
        # La articulación auxiliar PIC_LARM1 del efecto de velocidad ya
        # figura en las últimas 65 poses del padre. Verificarlo bit a bit.
        for s in moves:
            child=bank.clip(act[s].motion)
            parent=bank.clip(act[s-1].motion)
            assert child.frames==65 and parent.frames==335
            joint='PIC_LARM1'
            assert joint not in child.translation_bones+parent.translation_bones
            assert child.angles[:,child.rotation_bones.index(joint)].tobytes()==\
                   parent.angles[-65:,parent.rotation_bones.index(joint)].tobytes()
    def pose_key(a):
        return (a.bank,a.motion,a.frame_limit,a.extra_motions,
                [(e.frame,*e.words[:2]) for e in a.events(6) if e.words[0]<2])
    for s,src in aliases.items():
        assert act[s].bank==2 and act[s].extra_motions[1]==-1
        if src:assert pose_key(act[s])==pose_key(act[src])
    extra=origins(moves,act,profiles(cp,actor))
    if code=='KLL':
        # El controlador 316 mantiene vivo el disparo. Se conserva la
        # referencia NRA del AST 5 para todos los pasos de la continuación.
        for s in moves:extra[s]=[(bank.clip(act[s].motion).frames-1,15)]
    prepared=yamcha(raw,bank,act,moves) if code=='YMC' else (bank,act)
    return bsk,act,bank,hands,moves,aliases,extra,prepared

def compile_row(cp,inp,model,root,linked=False,*,rush=False):
    from combo_motion import make_model, np
    bsk,act,_,hands,moves,aliases,extra,(bank,prepared)=inp
    i,aid,form=(int(model[k]) for k in ('model','actor','code'))
    code=model['name'][2:]
    translated=dict(moves)
    if code=='CEL':
        # La rama de agarre del conversor AMV reconoce los indicadores
        # de contacto 0x02 en 1300 y 1812. Proporcionar allí las acciones
        # completas de 1303 y 1815, y conservar sus BSK PAL en el directorio.
        translated={s:(s-3 if s in (1303,1815) else s) for s in moves}
    else:translated={s:s for s in moves}
    keys={translated[s]:translated[moves[s]] for s in moves}
    actions=prepared.copy()
    actions.update({translated[k]:prepared[k] for k in moves})
    centers=[]
    summary=make_model(cp,aid,form,i,bsk,keys,hands,bank,actions,root,
                       extra={translated[k]:v for k,v in extra.items()},targets=centers)
    body=(root/f'{i}.moves').read_bytes()
    plane=(root/f'{i}.xz').read_bytes()
    mid,nv,nj,n,samples,poses=struct.unpack_from('<6I',body)
    start=24+nv*48
    data=start+16*n
    frames=data+poses*nj*48
    assert (i,n)==(mid,len(keys)) and len(body)==frames+20*samples
    assert len(plane)==120*poses+12*samples
    xyz=np.concatenate(centers)
    receive=np.stack([xyz[:,:,0]*.365+xyz[:,:,2]*.931,xyz[:,:,1]],axis=2).astype('<f4')
    assert np.isfinite(receive).all() and receive.shape==(poses,15,2)
    labels=bytearray()
    rows=[]
    with (ROOT/'build/data/combos.amv').open('rb') as f:
        f.seek(8+4*i)
        f.seek(struct.unpack('<I',f.read(4))[0])
        h=struct.unpack('<6I',f.read(24))
        assert h[:3]==(i,nv,nj) and body[24:start]==f.read(nv*48)
        base={s:(air,first,pose,count,hits) for s,air,first,pose,count,hits
              in struct.iter_unpack('<HHIIHH',f.read(16*h[3]))}
        palette=f.tell()
        for k,s in enumerate(sorted(moves,key=translated.get)):
            slot,air,first,p,count,hits=struct.unpack_from('<HHIIHH',body,start+16*k)
            assert slot==translated[s] and air==translated[moves[s]]
            replacing=s in REPLACE.get(code,())
            assert (s in base)==replacing
            if replacing:
                ground=s-512
                assert base[s][0]==s and base[s][2]==base[ground][2]
                assert base[s][3:]==(count,hits)
            elif rush:assert hits==1 and s in (1290,1802)
            else:assert hits==(1 if code=='CEL' and (not linked or s in (1303,1815)) else 0)
            labels.extend(struct.pack('<HHIIHH',s,moves[s],first,p,count,hits))
            tag=aliases[s]
            if tag:
                alt,first0,p0,n0,hits0=base[tag]
                assert (n0,hits0)==(count,hits)
                stride=48*nj
                f.seek(palette+p0*stride)
                assert f.read(count*stride)==body[data+p*stride:data+(p+count)*stride],(code,s,i,'palette')
                f.seek(palette+h[5]*stride+first0*20)
                assert f.read(count*20)==body[frames+first*20:frames+(first+count)*20],(code,s,i,'frames')
            rows.append((i,aid,form,s,moves[s],act[s].motion,count,hits,tag,summary[k][-1],
                         act[s].extra_motions[2],int(replacing)))
    if all(aliases.values()):return b'',0,rows
    assert not any(aliases.values()) and (poses<=samples if rush else poses==samples)
    return (body[:24]+labels+body[frames:]+receive.tobytes()+plane+body[data:frames],poses,rows)

def build(path,tmp):
    os.environ.setdefault('NUMBA_CACHE_DIR',str(tmp.resolve()))
    from combo_motion import ACTORS, Cpk
    cp=Cpk(path)
    with (ROOT/'tests/models.tsv').open(encoding='ascii') as f:
        models=list(csv.DictReader(f,delimiter='\t'))
    assert len(models)==58
    dirs=[0];entries=[];rates=[];info={}
    for aid,actor in enumerate(ACTORS):
        if actor[2:] in PATHS:
            inp=source(cp,actor)
            info[aid]=inp
            bsk,act,bank,hands,moves,alias,extra,_=inp
            for s in sorted(moves):
                action=act[s]
                n=bank.clip(action.motion).frames
                first=len(rates)
                for e in action.events(4):
                    rate=struct.unpack('>f',struct.pack('>I',e.words[0]))[0]
                    assert rate>0 and e.frame<n
                    rates.append((e.frame,rate))
                entries.append((aid,s,moves[s],alias[s],n,first,len(rates)-first,
                                int(s in REPLACE.get(actor[2:],()))))
        dirs.append(len(entries))
    assert len(entries)==22 and len(dirs)==22
    buf=bytearray(244);st=[len(buf)];samples=[];actors=[];rows=[]
    for i,model in enumerate(models):
        aid=int(model['actor'])
        actors.append(aid)
        assert i==int(model['model']) and ACTORS[aid]==model['name']
        if aid in info:
            data,n,row=compile_row(cp,info[aid],model,tmp)
            buf.extend(data);rows+=row
            for ext in ('.moves','.xz'):(tmp/f'{i}{ext}').unlink()
        else:n=0
        samples.append(n);st.append(len(buf))
    struct.pack_into('<4s60I',buf,0,b'UAM1',58,*st)
    h='/* Generado por tools/ult_motion216.py desde los BCM, BSK y AMM del PAL. */\n'
    for name,lst in (('Actor',actors),('First',dirs),('Size',samples)):
        h+='static const unsigned short ultMotion'+name+'216[]={'+','.join(map(str,lst))+'};\n'
    h+='typedef struct {unsigned short actor,slot,air,base,n,first,rates,replaces;} BLUltMotion216;\n'
    h+='static const BLUltMotion216 ultMotion216[]={\n'
    h+=''.join('    {'+','.join(map(str,r))+'},\n' for r in entries)+'};\n'
    h+='static const BLSpeed ultRates216[]={\n'
    h+=''.join('    {%d,%.9ef},\n'%r for r in rates)+'};\n'
    report='model\tactor\tform\tbsk\tair\tmotion\tsamples\twindows\talias\tadvance\taux\treplaces\n'
    report+=''.join('\t'.join(map(str,row))+'\n' for row in rows)
    print('UAM1',len(rows),'slots',sum(samples),'new samples',len(buf),'bytes',hashlib.sha256(buf).hexdigest())
    return [(ROOT/'vita/ult_motion216.h',h.encode('ascii')),
            (ROOT/'tests/ult_motion216.tsv',report.encode('ascii')),(OUT,buf)]

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='ult_motion217_') as name:
        for path,data in build(a.cpk,Path(name)):
            if a.check:assert path.read_bytes()==data,path
            elif not path.exists() or path.read_bytes()!=data:path.write_bytes(data)
