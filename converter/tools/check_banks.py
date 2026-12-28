"""Empaqueta únicamente los archivos usados por Arena 228."""
import hashlib
from pathlib import Path
import struct
import re
import zipfile
from catalogue import bank_path
if __package__:
    from .posebank import HEADER,MAP,validate_table
else:
    from posebank import HEADER,MAP,validate_table

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'build'
ID='BLVIT0228'

# Códigos de modelo del disco, ordenados como en tools/model_tables.py.
# Los nombres omiten los ceros iniciales del sufijo.
FORM_CODES = (
    (0,(1,2,20,21,22,30,31,32)),
    (1,(1,2,20,21,22)),
    (3,(1,2,20,21,22)),
    (5,(20,)),
    (10,(1,2)),
    (11,(1,2,3,4,20,21,22,23,24)),
    (12,(1,2,20,21,22)),
    (13,(20,30)),
)

def files():
    return ['eboot.bin','sce_sys/param.sfo','sce_sys/icon0.png','data/hud.rgba','data/combat.nau',
            'data/logos.blu','data/OPENING.mp4','data/ENDING.mp4','data/ENDING2.mp4','data/ENDING3.mp4','data/title.blu','data/title_start.blu','data/main.pal',
            'data/scene_light.bin','data/faces.bin','data/impact.amv','data/toon.bin','data/bl_motion_joints.bin','data/bl_body_joints.f32','data/combos.amv','data/battle.nau','data/scenes.mot','data/shared.mot','data/flow.bnd','data/lines.zstx','data/dialogue.bin','data/pal_bgm.nau','data/combat_jp.nau','data/select.ubc','data/room.rgba','data/zmap.ubc','data/zchron.bin','data/main_motion.pal','data/tutorial.nau','data/tutorial.ubc','data/tutorial.mot','data/tutorial_dub.nau','data/tutorial_pose.bmv','data/loadout.bin',*[f'data/battle{n}.rgba' for n in range(5)],
            *[f'data/panels{n}.bin' for n in range(5)],'data/menu.nau',*[f'data/pal{n}.bin' for n in range(5)],'data/venues.rgba','data/portraits.ubc','data/form_faces.ubc',
            'data/materials.bin','data/fx0.ubc','data/fx1.ubc','data/cameras.bin',
            'data/throws.bmv','data/scope.spt','data/impact_air.bin','data/select_bgm.nau','data/alt.bin','data/nap.bin','data/announce.nau','data/interface.nau','data/ambience.nau','data/ground.nau','data/spark.nau','data/spx.nau','data/body.nau','data/half.cam','data/rocket.nau','data/direction.amv','data/finish.bmv','data/basic.bmv','data/basic_air.bmv',
            'data/actors.mip','data/faces.mip','data/poses.amv','data/battle_lens.bin','data/versus.nau',
            'data/sky212.gxm','data/sky212.bmv','data/cloud212.bin','data/sky212.bin','data/sky212.nau','data/contest213.bmv','data/contest213.nau','data/sky_pose214.bmv','data/ult_motion217.amv',
            *[f'data/bg{n}.gxm' for n in range(13)],
            'data/stage.rgba',*[f'data/stage{n}.rgba' for n in range(1,13)],
            *[f'data/fighter{n}.bvg' for n in range(21)],
            *[f'data/form{i}_{code}.bvg' for i,codes in FORM_CODES for code in codes],
            'pieces/native208.mot','pieces/piece_dub.nau','pieces/pursuit.bmv',
            'pieces/cards219.bin','pieces/carddub219.nau',
            'data/front196.pal','data/trial197.pal','data/motion197.pal','data/select198.pal','data/stage198.pal','data/selvoice198.nau','data/picker199.pal','data/versus200.pal','data/cutin.pal','data/rounds.bmv','data/scene_pan.nau','data/fatigue.nau','data/ki219.nau','data/crush219.amv','data/ki206.amv','data/ki_throw.bmv','data/taunt207.bmv',
            'bank/poses227.b27','bank/links227.amv','bank/rush227.amv','bank/roles227.amv']

def title_ok(data):
    # TITLE_ID is a string in the SFO key table, not a match in the display title.
    if len(data)<20 or data[:4]!=b'\0PSF':return False
    keys,values,count=struct.unpack_from('<III',data,8)
    if not 20+16*count<=keys<=values<=len(data):return False
    for i in range(count):
        name,kind,size,cap,pos=struct.unpack_from('<HHIII',data,20+16*i)
        if data[keys+name:keys+name+9]==b'TITLE_ID\0':
            return (kind==0x204 and size<=cap and values+pos+cap<=len(data) and
                    data[values+pos:values+pos+size]==ID.encode('ascii')+b'\0')
    return False

def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as src:
        for b in iter(lambda:src.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def bank_layout():
    # Match the order as well as the dimensions expected by the compiled
    # read_bank. A stale table can otherwise address the wrong actor.
    text=(ROOT/'vita/bank_sizes.h').read_text('ascii')
    rows=re.findall(r'\{\s*(\d+(?:\s*,\s*\d+){5})\s*\}\s*,\s*/\*\s*(\w+)\s*\*/',text)
    expected=[Path(s).stem for s in files() if s.endswith('.bvg')]
    if [name for _,name in rows]!=expected:
        raise ValueError('Revisa la lista de bancos y ejecuta tools/model_tables.py')
    return {name:tuple(map(int,values.split(','))) for values,name in rows}

def amv_layout(layout):
    """AMV1 supplies each model's compact joint count, including costumes."""
    item=APP/'data/combos.amv'
    with item.open('rb') as f:
        magic,total,*offsets=struct.unpack('<4s59I',f.read(240))
        if (magic,total,offsets[0])!=(b'AMV1',58,240):raise ValueError('Directorio AMV1')
        offsets.append(item.stat().st_size)
        joints={}
        for i,(name,dimensions) in enumerate(layout.items()):
            start,end=offsets[i:i+2]
            if not start<end<=offsets[-1]:raise ValueError(f'AMV1 {name}')
            f.seek(start)
            model,nv,nj,count,samples,poses=struct.unpack('<6I',f.read(24))
            if not (i==model and 0<nv==dimensions[1]<=10000 and 0<nj<=192 and
                    0<count<=140 and 0<samples<=9000 and 0<poses<=6000 and
                    end-start==24+nv*48+count*16+poses*nj*48+samples*20):
                raise ValueError(f'Dimensiones de combos.amv incompatibles con {name}')
            joints[name]=nj
    return joints

def validate_bank(item,dimensions,nj):
    with item.open('rb') as f:
        tag,nv,ni,nf,w,h,rw,rh=HEADER.unpack(f.read(HEADER.size))
        suffix=int(item.stem.split('_')[1]) if item.stem.startswith('form') else 0
        if not (tag==b'BVG5' and w==h==2048 and rw in (256,512) and 0<rh<=2048 and
                0<ni<=524288 and ni%3==0 and 0<nv<=10000 and 0<nj<=192 and
                dimensions==(ni,nv,nf,rw,rh,suffix)):
            raise ValueError('Banco distinto al de vita/bank_sizes.h')
        validate_table(MAP.unpack(f.read(MAP.size)),nf)
        at=HEADER.size+MAP.size+w*h+rw*rh*4
        if item.stat().st_size!=at+ni*2+nv*12+nf*nj*48:
            raise ValueError('Tamano de paletas BVG5 incompatible con combos.amv')
        f.seek(at)
        if any(v>=nv for v, in struct.iter_unpack('<H',f.read(ni*2))):
            raise ValueError('Indice BVG5 fuera de la malla')

def validate_materials(item):
    definitions=(ROOT/'vita/material_ranges.h').read_text('ascii')
    n=int(re.search(r'#define\s+MAT_UV_COUNT\s+(\d+)u',definitions)[1])
    version=int(re.search(r'#define\s+MAT_GENERATION\s+0x([\dA-Fa-f]+)u',definitions)[1],16)
    if item.stat().st_size!=8+12*n+4194304:raise ValueError(item)
    with item.open('rb') as f:
        magic,gen=struct.unpack('<4sI',f.read(8))
        actual=int.from_bytes(hashlib.sha256(f.read()).digest()[:4],'little')
        if magic!=b'MAT1' or gen!=version or version!=actual:raise ValueError(item)

def validate_cameras(item,frames):
    with item.open('rb') as f:
        if f.read(8)!=struct.pack('<4sI',b'CAM1',108):raise ValueError(item)
        rows=[struct.unpack('<2I',f.read(8)) for _ in range(108)]
    if [n for _,n in rows]!=frames:raise ValueError('Las camaras no coinciden con los planos ZMV2')
    expected=872
    for start,n in sorted(rows):
        if start!=expected or not 0<n<=60000:raise ValueError(item)
        expected+=64*n
    if expected!=item.stat().st_size:raise ValueError(item)

def validate_body(item):
    # BCV1 has exactly two independent BSE1 sections, US then JP.
    expected=(31,140,141,142,196,197,199,200,214,215,217,218,219,220,221,222)
    if item.stat().st_size!=378802:raise ValueError('BCV1 length')
    data=item.read_bytes()
    if struct.unpack_from('<4sII',data)!=(b'BCV1',189998,188792):raise ValueError('BCV1 header')
    pos=12
    for span in (189998,188792):
        end=pos+span
        if struct.unpack_from('<I',data,pos)!=(len(expected),):raise ValueError('BCV1 count')
        entry=pos+4
        pos=entry+8*len(expected)
        for i,key in enumerate(expected):
            cid,hz,n=struct.unpack_from('<HHI',data,entry+8*i)
            if cid!=key or hz!=22050 or not 26<=n<=end-pos:raise ValueError('BCV1 directory')
            samples,=struct.unpack_from('<I',data,pos)
            if not 0<samples<=1000000 or 8+18*((samples+31)//32)!=n:raise ValueError('BCV1 ADX')
            pos+=n
        if pos!=end:raise ValueError('BCV1 section')
    if hashlib.sha256(data).hexdigest()!='bcee27c822639dfa6967ecb40562253c159c74abac87057dcaac857295b52611':
        raise ValueError('BCV1 SHA-256')


ROCKET_SHA256 = 'b48d396191d613bd0882484d08ae148c01bf517536193633f7599009f00878df'
DIRECTION_SHA256 = '2b876bd73730735619da93a7bd25fcf54aa7797e3786318b2c46c8f63a15557d'

def validate_rocket(item):
    if item.stat().st_size!=96732:raise ValueError('RKT1 length')
    data=item.read_bytes()
    chunks=(81808,7292,7616)
    if struct.unpack_from('<4s3I',data)!=(b'RKT1',*chunks):raise ValueError('RKT1 header')
    pos=16
    for part,size in enumerate(chunks):
        end=pos+size
        expected=((1,56230),(2,53248),(3,35840)) if part==0 else ((110,12916 if part==1 else 13483),)
        if struct.unpack_from('<I',data,pos)!=(len(expected),):raise ValueError('RKT1 count')
        entry=pos+4
        pos=entry+8*len(expected)
        for i,(cid,samples) in enumerate(expected):
            n=8+18*((samples+31)//32)
            if struct.unpack_from('<HHI',data,entry+8*i)!=(cid,22050 if part else 44100,n):
                raise ValueError('RKT1 directory')
            if pos+n>end or struct.unpack_from('<I',data,pos)!=(samples,):raise ValueError('RKT1 ADX')
            pos+=n
        if pos!=end:raise ValueError('RKT1 section')
    if hashlib.sha256(data).hexdigest()!=ROCKET_SHA256:raise ValueError('RKT1 SHA-256')

def validate_direction(item):
    if item.stat().st_size!=1576736:raise ValueError('DAM1 length')
    data=item.read_bytes()
    if struct.unpack_from('<4s7I',data)!=(b'DAM1',6,7612,120,4,520,260,0):
        raise ValueError('DAM1 header')
    for i,slot in enumerate((1120,1121,1632,1633)):
        if struct.unpack_from('<HHIIHH',data,32+16*i)!=(slot,1632+i%2,130*i,130*(i//2),130,0):
            raise ValueError('DAM1 motion')
    if hashlib.sha256(data).hexdigest()!=DIRECTION_SHA256:raise ValueError('DAM1 SHA-256')

def validate_finish(item):
    size=3804796
    if item.stat().st_size!=size:
        raise ValueError(f'FIN1 size: {item}')
    buf=item.read_bytes()
    if (struct.unpack_from('<4sI',buf)!=(b'FIN1',size) or
        hashlib.sha256(buf).hexdigest()!='0ec7bff60fce3d20113ec638cac47eed0126df00001ef5d521a69a8226c1d644'):
        raise ValueError(f'FIN1 invalid bank: {item}')


def validate_extra(layout,joints):
    data=APP/'data'
    with (data/'throws.bmv').open('rb') as f:
        magic,length,n,m=struct.unpack('<4sIII',f.read(16))
        if (magic,n,m)!=(b'THR1',58,6) or length!=f.seek(0,2):raise ValueError('THR1 directory')
        def readat(offset,fmt):
            size=struct.calcsize(fmt)
            if offset<1640 or offset+size>length:raise ValueError('THR1 offset')
            f.seek(offset)
            return struct.unpack(fmt,f.read(size))
        f.seek(16)
        rows=list(struct.iter_unpack('<7I',f.read(7*58*4)))
        counts=[]
        for i,(name,record) in enumerate(zip(layout,rows)):
            bones,nj,waist,hand,foot=readat(record[0],'<5I')
            if not (0<bones<=320 and nj==joints[name] and max(waist,hand,foot)<bones and record[0]+20+bones*64+nj*52<=length):
                raise ValueError(f'THR1 model {i}')
            counts.append(bones)
        checked=set()
        for actor,row in enumerate(rows):
            for slot,offset in enumerate(row[1:]):
                if (offset,actor) in checked:continue
                frames,keys,begin,*maps=readat(offset,'<61I')
                if not (0<frames<=512 and 0<keys<=256 and 1640<=begin<=length-48*keys*frames):raise ValueError('THR1 clip')
                indices=range(58) if slot%3==2 else [actor]
                for model in indices:
                    num,index=counts[model],maps[model]
                    if any((v&65535)>keys or (v and not (v&65535)) for v in readat(index,f'<{num}I')):
                        raise ValueError('THR1 animation map')
                checked.add((offset,actor))
    with (data/'alt.bin').open('rb') as f:
        head=struct.unpack('<4s117I',f.read(472))
        end=f.seek(0,2)
        items=sorted(o for o in head[2:] if o)
        if head[:2]!=(b'ALT1',58) or len(items)!=45 or items[0]!=472 or not head[116]:raise ValueError('ALT1')
        for pos,bound in zip(items,items[1:]+[end]):
            f.seek(pos)
            n,=struct.unpack('<I',f.read(4))
            if n&3 or pos+n+4!=bound:raise ValueError('ALT1 size')
            while n:
                target,at,size=struct.unpack('<3I',f.read(12))
                if target>2 or (at|size)&3 or not size or size+12>n:raise ValueError('ALT1 record')
                f.seek(size,1)
                n-=12+size
    with (data/'nap.bin').open('rb') as f:
        if struct.unpack('<4s3I',f.read(16))!=(b'NAP1',167,564,102) or f.seek(0,2)!=355520:raise ValueError('NAP1')
        f.seek(-2*666,2)
        if max(struct.unpack('<666H',f.read()))>=167:raise ValueError('NAP1 index')
    validate_body(data/'body.nau')
    validate_rocket(data/'rocket.nau')
    validate_direction(data/'direction.amv')
    validate_finish(data/'finish.bmv')
    with (data/'spx.nau').open('rb') as f:
        if struct.unpack('<4sIII',f.read(16))!=(b'SPV1',108,2,22050):raise ValueError('SPV1')
        p=struct.unpack('<217I',f.read(217*4))
        if p[0]!=884 or p[-1]!=f.seek(0,2) or any(x>y or y-x>65536 for x,y in zip(p,p[1:])):raise ValueError('SPV1 directory')
    with (data/'half.cam').open('rb') as f,(data/'cameras.bin').open('rb') as ref:
        if struct.unpack('<4sI',f.read(8))!=(b'HCF1',108):raise ValueError('HCF1')
        ref.seek(8)
        if f.read(864)!=ref.read(864) or f.seek(0,2)!=ref.seek(0,2):raise ValueError('HCF1 directory')
    with (data/'spark.nau').open('rb') as f:
        tag,count,sound,hz,n=struct.unpack('<4sIHHI',f.read(16))
        if (tag,count,sound,hz)!=(b'SPK1',1,86,44100) or not 16+n==f.seek(0,2)<=65536:raise ValueError('SPK1 directory')
    with (data/'ground.nau').open('rb') as f:
        tag,table,count=struct.unpack('<4s65sI',f.read(73))
        if tag!=b'GRD1' or count!=8 or max(table)>=count:raise ValueError('GRD1 directory')
        clips=list(struct.iter_unpack('<HHI',f.read(8*count)))
        if any(idx!=i+1 or hz!=44100 or not size for i,(idx,hz,size) in enumerate(clips)):raise ValueError('GRD1 clip')
        if not 73+8*count+sum(n for _,_,n in clips)==f.seek(0,2)<=262144:raise ValueError('GRD1 length')
    with (data/'ambience.nau').open('rb') as f:
        if f.read(4)!=b'ENV1':raise ValueError('ENV1')
        layers=list(struct.iter_unpack('<BBH',f.read(104)))
        n=struct.unpack('<I',f.read(4))[0]
        if len(layers)!=26 or n!=12 or not 112<f.seek(0,2)<=2097152:raise ValueError('ENV1 dimensions')
        if sum(bool(x[2]) for x in layers)!=15:raise ValueError('ENV1 layers')
    with (data/'interface.nau').open('rb') as f:
        tag,*g,n=struct.unpack('<4s20HI',f.read(48))
        if tag!=b'UIS1' or n!=20 or min(g)<1 or max(g)>1000 or not 208<f.seek(0,2)<=1048576:raise ValueError('UIS1')
    with (data/'announce.nau').open('rb') as f:
        tag,us,jp,n=struct.unpack('<4s3I',f.read(16))
        if tag!=b'ANN1' or not us or not jp or n!=23 or f.seek(0,2)!=us+jp+12:raise ValueError('ANN1')
    with (data/'select_bgm.nau').open('rb') as f:
        if struct.unpack('<4sIII',f.read(16))!=(b'BGM1',48000,37,4):
            raise ValueError('BGM1')
    with (data/'impact_air.bin').open('rb') as f:
        if struct.unpack('<4sIII',f.read(16))!=(b'AIR1',(data/'impact_air.bin').stat().st_size,58,5568):
            raise ValueError('AIR1')
    with (data/'scope.spt').open('rb') as f:
        magic,total,*offsets=struct.unpack('<4s60I',f.read(244))
        if (magic,total,offsets[0])!=(b'SPT1',58,244) or offsets[-1]!=f.seek(0,2):
            raise ValueError('SPT1 directory')
        for i in range(total):
            f.seek(offsets[i])
            model,poses,samples,land,air=struct.unpack('<5I',f.read(20))
            size=20+120*(376+poses)+12*samples+128*(land+air)
            if model!=i or not poses or not samples or not land or not air or offsets[i+1]-offsets[i]!=size:
                raise ValueError(f'SPT1 model {i}')
    for name,length,tag in (('versus.nau',44116952,b'VSB1'),('battle_lens.bin',17803336,b'BCL1')):
        with (data/name).open('rb') as f:
            if f.read(4)!=tag or f.seek(0,2)!=length:raise ValueError(name)
    slots_covered=[set() for _ in layout]
    physical=0
    for filename in ('basic.bmv','basic_air.bmv'):
        with (data/filename).open('rb') as f:
            magic,total,*offsets=struct.unpack('<4s60I',f.read(244))
            if (magic,total,offsets[0])!=(b'BMV1',58,244) or offsets[-1]!=f.seek(0,2) or offsets[-1]>=1<<31:
                raise ValueError(f'BMV1 {filename}')
            for i,name in enumerate(layout):
                start,end=offsets[i:i+2]
                f.seek(start)
                model,nj,slots,n=struct.unpack('<4I',f.read(16))
                if model!=i or not 1<=slots<=192 or nj!=joints[name] or not 0<n<=8192 or end-start!=16+16*slots+n*(136+nj*24):
                    raise ValueError(f'BMV1 {filename} {name}')
                physical+=n
                for slot,_,first,count in struct.iter_unpack('<4I',f.read(slots*16)):
                    if slot>=1024 or slot in slots_covered[i] or not count or first+count>n:
                        raise ValueError(f'BMV1 {filename} {name} {slot}')
                    slots_covered[i].add(slot)
    if physical!=637693 or any(len(slots)!=338 for slots in slots_covered):raise ValueError('Cobertura BMV1')
    with (data/'poses.amv').open('rb') as f:
        magic,total,*offsets=struct.unpack('<4s59I',f.read(240))
        if (magic,total,offsets[0])!=(b'APV1',58,240):raise ValueError('Directorio APV1')
        offsets.append(f.seek(0,2))
        if offsets[-1]>=1<<31:raise ValueError('Desplazamiento APV1 fuera de rango')
        for i,name in enumerate(layout):
            start,end=offsets[i:i+2]
            f.seek(start)
            model,nj,slots,n=struct.unpack('<4I',f.read(16))
            if model!=i or not 1<=slots<=96 or nj!=joints[name] or end-start!=16+16*slots+n*(16+nj*48):
                raise ValueError(f'APV1 {name}')
            last=-1
            for slot,_,first,count in struct.iter_unpack('<4I',f.read(slots*16)):
                if slot<=last or not 1<=count<=180 or first+count>n:raise ValueError(f'APV1 {name} {slot}')
                last=slot
    with (data/'actors.mip').open('rb') as f:
        magic,total,*offsets=struct.unpack('<4s60I',f.read(244))
        if magic!=b'MIP1' or total!=58 or offsets[0]<244 or offsets[-1]!=f.seek(0,2):raise ValueError('MIP1')
        for i,(name,dimensions) in enumerate(layout.items()):
            if offsets[i+1]-offsets[i]!=5505024+dimensions[1]*12:raise ValueError(f'MIP1 {name}')

    with (data/'faces.mip').open('rb') as f,(data/'faces.bin').open('rb') as shapes:
        magic,total,*offsets=struct.unpack('<4s60I',f.read(244))
        refs=struct.unpack('<59I',shapes.read(236))
        if magic!=b'FMP1' or total!=58 or offsets[0]<244 or offsets[-1]!=f.seek(0,2):raise ValueError('FMP1')
        for i,name in enumerate(layout):
            shapes.seek(refs[i])
            h=struct.unpack('<24I',shapes.read(96))
            if offsets[i+1]-offsets[i]!=2752512+sum(h[7:23:2])*12:raise ValueError(f'FMP1 {name}')

PIECE_FILES={
 'pieces/cards219.bin':(44711912,b'LCB1','e48c5e5b9b5549f1779619baac954c07a0e1bc22f04604329cd01dfdf2ef1cbd'),
 'pieces/carddub219.nau':(85016830,b'LDV1','e61a0953d2028aa1b9a5da1d5259dd8d9c425209c7ef7a8076806adf530f4cd1'),
 'pieces/native208.mot':(775772652,b'ZM60','af5ac4325251cba3a7c5a4fc598e388af0c157a65a5737afb2578d42c4b5a22b'),
 'pieces/piece_dub.nau':(64610512,b'BLD1','dae8e2e4443def2339e3849eb8ee709c0f0bd7575b7c06769c14488777332406'),
 'pieces/pursuit.bmv':(101806036,b'BPV1','bb44b1d4a727556bc0cbde4faaf5609becc5745c5f232a3c5c9bdff2d9a24623')}
def validate_pieces(root):
    for name,(size,magic,expected)in PIECE_FILES.items():
        path=root/name
        with path.open('rb') as f:
            if path.stat().st_size!=size or f.read(4)!=magic:raise ValueError(name)
            f.seek(0)
            h=hashlib.sha256()
            for chunk in iter(lambda:f.read(1<<20),b''):h.update(chunk)
            if h.hexdigest()!=expected:raise ValueError(name)

def validate_assets():
    validate_pieces(APP)
    layout=bank_layout()
    joints=amv_layout(layout)
    validate_extra(layout,joints)
    frames=[0]*108
    if not title_ok((APP/'sce_sys/param.sfo').read_bytes()):raise ValueError('TITLE_ID incorrecto')
    for rel in files()[1:]:
        item=bank_path(APP,rel)
        size=item.stat().st_size
        if not size:raise ValueError(rel)
        if rel in ('data/fx0.ubc','data/fx1.ubc') and size!=4194304:raise ValueError(rel)
        if rel=='data/flow.bnd':
            data=item.read_bytes()
            if len(data)<244 or len(data)>1500000:raise ValueError(rel)
            magic,n,*offset=struct.unpack_from('<4s60I',data)
            if magic!=b'FBD1' or n!=58 or offset[0]!=244 or offset[-1]!=len(data):raise ValueError(rel)
            for i,(start,end) in enumerate(zip(offset,offset[1:])):
                if not 244<=start<start+40<=end<=len(data):raise ValueError(rel)
                model,nv,ni,nj=struct.unpack_from('<4I',data,start)
                if i!=model or not (0<nv<=600 and 0<ni<=3000 and ni%3==0 and 0<nj<=24):raise ValueError(rel)
                if end-start!=((40+nv*28+ni*2+3)&~3):raise ValueError(rel)
                if max(struct.unpack_from('<%dH'%ni,data,start+40+nv*28))>=nv:raise ValueError(rel)
                if any(struct.unpack_from('<I',data,start+64+28*j)[0]>=nj for j in range(nv)):raise ValueError(rel)
        if rel=='data/materials.bin':validate_materials(item)
        if rel.startswith('data/bg') and rel.endswith('.gxm'):
            with item.open('rb') as f:tag,i,nt,ng,nb,meta,body,ni=struct.unpack('<4s7I',f.read(32))
            if not (tag==b'BGV1' and i==int(item.stem[2:]) and 0<nt<=64 and 0<ng<=64 and 0<nb<=512 and
                    meta==((nt*24+ng*48+nb*32+15)&~15) and ni>0 and ni%3==0 and body>0 and size==48+meta+body):
                raise ValueError(rel)
        if rel=='data/scene_light.bin':
            with item.open('rb') as f:header=f.read(8)
            if header!=struct.pack('<4sI',b'SLT1',108) or size!=2101568:raise ValueError(rel)
        if rel in ('data/impact.amv','data/battle.nau','data/bl_motion_joints.bin'):
            with item.open('rb') as f:header=f.read(16)
            magic,models,b,c=struct.unpack('<4s3I',header)
            if rel.endswith('impact.amv') and ((magic,models,b,c)!=(b'IMP1',58,8,6) or size<16+96*58*8):raise ValueError(rel)
            if rel.endswith('battle.nau') and magic!=b'BSE1':raise ValueError(rel)
            if rel.endswith('bl_motion_joints.bin') and (magic!=b'JNT1' or models!=58 or b!=244 or size!=26599564):raise ValueError(rel)
        if rel=='data/bl_body_joints.f32' and size!=58*376*15*12:raise ValueError(rel)
        if rel in ('data/toon.bin','data/faces.bin'):
            with item.open('rb') as f:idx=struct.unpack('<59I',f.read(236))
            if idx[0]!=236 or idx[-1]!=size or any(hi<=lo for lo,hi in zip(idx,idx[1:])):raise ValueError(rel)
        if rel=='data/main.pal' and size!=12*960*544*4:raise ValueError(rel)
        if rel.endswith('.bin') and rel.startswith('data/pal'):
            with item.open('rb') as f:tag,w,h,n=struct.unpack('<4sIII',f.read(16))
            if tag!=b'MNU1' or w!=2048 or h>2048 or n!=88 or size!=16+n*12+w*h*4:raise ValueError(rel)
        if rel.endswith('.rgba'):
            expected=960*544*4 if rel=='data/room.rgba' else 1024*576*4 if rel.startswith('data/battle') else 1024*512*4 if rel=='data/hud.rgba' else 1280*600*4
            if size!=expected:raise ValueError(rel)
        elif rel=='data/portraits.ubc' and size!=9*1024*1024:raise ValueError(rel)
        elif rel=='data/form_faces.ubc' and size!=4194304:raise ValueError(rel)
        elif rel.endswith('.bvg'):
            try:
                validate_bank(item,layout[item.stem],joints[item.stem])
            except (ValueError, struct.error) as error:
                raise ValueError(f'{rel}: {error}') from error
        elif rel in ('data/scenes.mot','data/shared.mot'):
            with item.open('rb') as src:
                tag,total,_,_=struct.unpack('<4s3I',src.read(16))
                rows=[struct.unpack('<4I',src.read(16)) for _ in range(108)]
            for i,(start,n,_,_) in enumerate(rows):
                if start:
                    if frames[i]:raise ValueError(f'Escena ZMV2 duplicada {i}')
                    frames[i]=n
            entries=[r for r in rows if r[0]]
            if tag!=b'ZMV2' or total!=108 or len(entries)!=(16 if rel=='data/scenes.mot' else 92):raise ValueError(rel)
            if any(not (1744<=start<size and 0<n<=60000 and 0<count<=4 and 32<stride<=131072) for start,n,count,stride in entries):raise ValueError(rel)
        elif rel in ('data/lines.zstx','data/dialogue.bin','data/pal_bgm.nau'):
            with item.open('rb') as src:tag,n,m,k=struct.unpack('<4s3I',src.read(16))
            if rel.endswith('.zstx') and (tag!=b'ZTX1' or n!=108 or m>144 or k!=5):raise ValueError(rel)
            if rel.endswith('.bin') and (tag,n,m,k)!=(b'BLD1',48000,108,512):raise ValueError(rel)
            if rel.endswith('.nau') and (tag,n,m,k)!=(b'BGM1',48000,37,22):raise ValueError(rel)
        elif rel=='data/trial197.pal' and size!=20*1048576:raise ValueError(rel)
        elif rel=='data/motion197.pal' and size!=228525887:raise ValueError(rel)
        elif rel=='data/front196.pal' and size!=53*1048576:raise ValueError(rel)
        elif rel=='data/main_motion.pal' and size!=25165824:raise ValueError(rel)
        elif rel=='data/tutorial.ubc' and size!=54*524288:raise ValueError(rel)
        elif rel=='data/tutorial.nau':
            with item.open('rb') as fd:
                if size<2048 or fd.read(8)!=struct.pack('<4sI',b'TUV1',size):raise ValueError(rel)
        elif rel=='data/tutorial.mot':
            with item.open('rb') as fd:
                if size<1024 or fd.read(8)!=struct.pack('<4sI',b'ZMV2',7):raise ValueError(rel)
        elif rel=='data/tutorial_dub.nau':
            with item.open('rb') as fd:
                if size<1024 or fd.read(16)!=struct.pack('<4s3I',b'BLD1',48000,7,512):raise ValueError(rel)
        elif rel=='data/tutorial_pose.bmv':
            with item.open('rb') as fd:
                if size<244 or fd.read(8)!=struct.pack('<4sI',b'BMV1',58):raise ValueError(rel)
                fd.seek(240)
                if fd.read(4)!=struct.pack('<I',size):raise ValueError(rel)
        elif rel=='data/zchron.bin' and size!=66383188:raise ValueError(rel)
        elif rel=='data/zmap.ubc' and size!=29362504:raise ValueError(rel)
        elif rel=='data/fatigue.nau' and size!=505966:raise ValueError(rel)
        elif rel=='data/ult_motion217.amv':
            if size!=13649076 or digest(item)!='6937cb244a078223958363b2e0d08443594a7376df669f8340c5044c0c3ba5d1':raise ValueError(rel)
        elif rel=='data/ki219.nau':
            if size!=4484206 or digest(item)!='c586ee4d1921dde8fb7297932a5bf69ca5238db20aa8749e03a81134fa7f0407':raise ValueError(rel)
        elif rel=='data/crush219.amv':
            if size!=15260812 or digest(item)!='18ea4c0acb27b93c54d9d1aa8890a1f63f7fb71fb41678965f4c82bf29dbae52':raise ValueError(rel)
        elif rel=='data/ki206.amv' and size!=517244660:raise ValueError(rel)
        elif rel=='data/ki_throw.bmv' and size!=7216296:raise ValueError(rel)
        elif rel=='data/taunt207.bmv':
            with item.open('rb') as f:header=f.read(8)
            if size!=54242500 or header!=struct.pack('<4sI',b'BTV1',58):raise ValueError(rel)
        elif rel=='data/scene_pan.nau' and size!=5557652:raise ValueError(rel)
        elif rel=='data/rounds.bmv' and size!=2896248:raise ValueError(rel)
        elif rel=='data/cutin.pal' and size!=20971520:raise ValueError(rel)
        elif rel=='data/versus200.pal' and size!=2097152:raise ValueError(rel)
        elif rel=='data/picker199.pal' and size!=2097152:raise ValueError(rel)
        elif rel=='data/loadout.bin' and size!=20973760:raise ValueError(rel)
        elif rel=='data/select198.pal' and size!=20971520:raise ValueError(rel)
        elif rel=='data/stage198.pal' and size!=182441172:raise ValueError(rel)
        elif rel=='data/selvoice198.nau' and size!=884562:raise ValueError(rel)
        elif rel=='data/select.ubc' and size!=33559348:raise ValueError(rel)
        elif rel.startswith('data/panels'):
            with item.open('rb') as f:tag,w,h,n=struct.unpack('<4sIII',f.read(16))
            if tag!=b'PNL1' or w!=2048 or h>2048 or n!=267 or size!=16+n*8+w*h*4:raise ValueError(rel)
        elif rel in ('data/combat.nau','data/combat_jp.nau'):
            with item.open('rb') as src:
                tag,rate,intro,loop,*lengths=struct.unpack('<4s74I',src.read(300))
            if tag!=b'NAU3' or rate!=48000 or not loop or not all(lengths) or size!=300+sum(lengths)+4*(intro+loop):
                raise ValueError(rel)

    validate_cameras(APP/'data/cameras.bin',frames)
