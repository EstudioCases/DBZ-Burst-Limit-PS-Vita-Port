"""Build tutorial movie pack. Reads original SPX, BCCMN, DR_CMN, and model resources."""
from catalogue import lookup
from collections import Counter
import scene_face
from drama_text import OutlinedFont, LANG, Image
from drama_shared import np, actor_transform, effective_clips, screen
from drama_lips import roles,pack_track
import argparse,json,struct,functools,io
from pathlib import Path
import drama_shared as ds
from dialogue import motion_banks,read_scene
from shared_motion import shared_bank,size_class
from drama_lips import cue_table,read_amk
from pack_tutorial_voice import DRAMA
from mesh import amb_records
from cpk import Cpk
PAL_IDS={'GOK':0,'GHS':1,'GHM':2,'KLL':4,'PIC':6}
def cast(image,group,roles):
    # 821C42CC..4380 course cast. Exercise 9 starts Gohan grounded.
    roster=({'GHS':(0,0),'PIC':(0,0)},{'GHS':(2,0),'KLL':(0,0)},
            {'GHM':(0,0),'GOK':(0,1)},{'PIC':(0,0)},
            {'GHM':(0,1),'GOK':(0,1)})[group]
    for slot in sorted(roles):
        actor='PIC' if slot==16 else list(roster)[slot]
        suit,state=roster[actor]
        pal=PAL_IDS[actor]
        model=lookup('lesson_models')[pal][state]
        yield slot,actor,10*suit+model,size_class(image,pal,state)
cast_for=cast
def render(source,acquire,pose,cam,key,scene,file,local=False):
    views=[]
    tracks=scene['shots']
    visible={int(ref[0]) for s in tracks for ref in s['clips']}
    visible.update(q['args'][0] for s in tracks for q in s['conditional'] if q['op']==26)
    cast={};classes={};stride=32
    start=file.tell()
    N=(scene['ticks']+1)//2
    for slot,code,form,cls in cast_for(source,scene['episode'],visible):
        classes[slot]=cls
        aid,rig,used,skin=acquire(code,form)
        cast[slot]=dict(code=code,form=form,i=len(cast),visible=True,pose=None,p=np.zeros(3),yaw=0,T=np.eye(4))
        file.write(struct.pack('<4I',aid,form,len(skin),len(used)))
        file.write(skin.tobytes())
        stride+=len(used)*64
    assert 0<len(cast)<=4 and stride<131072,(key,visible)
    addr=file.tell()
    file.write(bytes(4*N))
    offsets=[];prior=None;num=0
    lastcam=None;lastview=None
    for ordinal,shot in enumerate(tracks):
        setup=shot['camera']
        if setup:lastcam=setup
        commands=[c for c in shot['commands'] if c['op'] in (16,17,68)]
        commands+=effective_clips(shot,classes)
        commands.sort(key=lambda c:c['at'])  # preserve SPX call order on each tick
        next_cmd=0
        for frame in range((shot['start']+1)//2,(shot['end']+1)//2):
            assert frame==len(offsets)
            while next_cmd<len(commands) and commands[next_cmd]['at']<=2*frame:
                q=commands[next_cmd];next_cmd+=1
                op=q['op'];args=q['args']
                if args[0] not in cast:continue
                a=cast[args[0]]
                if op==68:a['visible']=bool(args[1])
                elif op in (16,17):
                    if op==16:a['p']=args[2:5]
                    else:a['yaw']=args[2]
                    a['T']=actor_transform(a['p'],a['yaw'])
                elif op==26:
                    motion=scene['motions'][str(args[2])]
                    if not local and motion['bank']!=16:continue
                    a['pose']=pose(a['code'],a['form'],motion['index'],motion['bank']) if local else pose(a['code'],a['form'],motion['index'])
                    a['since']=q['at'];a['loop']=bool(args[1]&8)
            for role,a in cast.items():
                if a['pose'] is None:continue
                n=len(a['pose'][0]);i=(2*frame-a['since'])//2
                a['sample']=i%n if a['loop'] else min(i,n-1)
            ct=lastcam;viewpair=None
            if local or (ct and ct[0]==4):
                index=ordinal if local and (not ct or ct[0]!=5) else ct[1]
                view,lens=cam[index]
                take=min(len(view)-1,(2*frame-shot['start'])//2)
                viewpair=(view[take],lens[take])
            elif ct and len(ct)>=7:
                dst,src=cast.get(ct[2]),cast.get(ct[4])
                if dst and src and src['pose'] is not None and dst['pose'] is not None:
                    def point(a,loc):
                        v=a['pose'][1][a['sample'],loc-21]
                        return a['T'][:3,:3]@v+a['T'][:3,3]
                    target=point(dst,ct[3]);eye=point(src,ct[5])
                    pitch,roll=src['pose'][2][src['sample'],ct[5]-21]
                    if np.linalg.norm(eye-target)>.01:viewpair=screen(eye,target,pitch,roll)
            if viewpair is not None:lastview=viewpair
            if lastview is None:viewpair=(np.eye(4),np.zeros(4))
            else:viewpair=lastview
            view,lens=viewpair
            views.append(np.r_[view[:3,:4].ravel(),lens])
            transforms=[];mask=0
            for slot,a in cast.items():
                if not a['visible'] or a['pose'] is None or lastview is None:continue
                mat=a['pose'][0][a['sample']]
                projected=view@a['T']@mat
                transforms.append(projected[:,:3].transpose(0,2,1).astype('<f4').tobytes())
                mask|=1<<a['i']
            frame_data=struct.pack('<4f4I',*lens,mask,0,0,0)+b''.join(transforms)
            if mask:num+=1
            if prior!=frame_data:
                position=file.tell()
                file.write(frame_data)
                prior=frame_data
            offsets.append(position)
        # Run trailing visibility commands before the next change of camera.
        for q in commands[next_cmd:]:
            role=q['args'][0]
            if q['op']==68 and role in cast and q['at']<=shot['end']:
                cast[role]['visible']=bool(q['args'][1])
    assert len(offsets)==N
    end=file.tell();file.seek(addr);file.write(np.asarray(offsets,'<u4').tobytes());file.seek(end)
    print(key,'frames',num,N,'rigs',len(cast),'bytes',end-start,flush=True)
    return (start,N,len(cast),stride),np.asarray(views,"<f4"),cast,classes,offsets

def subtitles(archive,scenes,f):
    font=OutlinedFont(Cpk(archive),40)
    pages={s.gid:s.pixels() for s in font.bank}
    chars=sorted(set(''.join(val for j in scenes.values() for cue in j['events'] for val in cue['texts'].values()))-{' ','\n'})
    atlas=Image.new('RGBA',(512,512))
    assert len(chars)<144
    for i,c in enumerate(chars):
        glyph=font.glyphs[c]
        atlas.paste(pages[glyph.gid].crop(glyph.uv),(i%12*42+1,i//12*42+1))
    table=f.tell()
    f.write(bytes(7*8));f.write(atlas.tobytes())
    offsets=[]
    for item in scenes.values():
        text=item['events']
        assert len(text)<=32
        offsets.append((f.tell(),item['ticks']))
        f.write(struct.pack('<II',len(text),len(item['shots'])))
        for shot in item['shots']:
            speakers=0
            for a,b,cmd in shot['clips']:
                if a in (0,1):speakers|=1<<a
            f.write(struct.pack('<4I',shot['start'],shot['end'],speakers,shot['op']))
        for cue in text:f.write(struct.pack('<2I',cue['start'],cue['end']))
        for lang in LANG:
            for cue in text:
                content=cue['texts'][lang]
                lines=content.split('\n')
                entries=[]
                for line_no,line in enumerate(lines):
                    run=[];dx=0
                    for ch in line.strip():
                        if ch==' ':dx+=10;continue
                        g=font.glyphs[ch];i=chars.index(ch)
                        run.append((i,dx+g.bearing_x))
                        dx+=g.bearing_x+g.advance-1
                    scale=min(.80,892./max(1.,dx+6))
                    y=505-33*(len(lines)-line_no)
                    for i,x in run:entries.append((i,round((480+scale*(x-dx/2))*16),y,round(scale*40*16)))
                assert len(entries)<=128
                f.write(struct.pack('<I',len(entries)))
                for entry in entries:f.write(struct.pack('<4H',*entry))
                f.write(bytes((128-len(entries))*8))
    f.seek(table)
    for row in offsets:f.write(struct.pack('<2I',*row))
    return table


def run(cpk,image,out,header):
    c=Cpk(cpk);img=None
    mb=motion_banks(c.read('PAC/CMN/CH/BCCMN/BCCMN.AMB'))
    bank=shared_bank(c)
    raw=next(bytes(v)for _,kind,v in amb_records(c.read('PAC/CMN/DR/DR_CMN.AMB'))if kind==5)
    keys=[i for i in range(struct.unpack_from('>I',raw,16)[0]) if struct.unpack_from('>H',raw,32+8*i)[0]]
    cam=dict(zip(keys,ds.camera(raw)))
    @functools.lru_cache(maxsize=10)
    def acquire(code,form):
        return ds.mesh(c,code,form,ds.ROOT/'build/data')
    @functools.lru_cache(maxsize=4)
    def pose(code,form,index):
        aid,rig,used,skin=acquire(code,form)
        clip=bank.clip(index)
        mat,points=ds.shared_pose(rig,used,clip)
        return mat,points,ds.angles(clip)
    lookup=[];views=[];scenes={};entries=[];mouth=[];expressions=[];cuesall=[];tables=[]
    actions=scene_face.read_actions(c.read('PAC/CMN/CH/BCCMN/BCCMN.AMB'),4)
    models=scene_face.load_models(ds.ROOT/'tests/models.tsv',ds.ROOT/'build/data/faces.bin')
    with out.open('w+b') as stream:
        stream.write(struct.pack('<4s3I',b'ZMV2',7,0,0)+bytes(16*7))
        for group,(key,_) in zip((0,0,1,1,2,3,4),DRAMA):
            item=read_scene(key,c,None,mb)
            item['episode']=group
            item['motions']={str(i):row for i,row in item['motions'].items()}
            assert all(x['bank']==16 for x in item['motions'].values())
            tracks=list(read_amk(c.read(f'PAC/CMN/DR/AMK/DRAMA_{key}_VOX.AMK')))
            cues=list(cue_table(c,key,'US'))
            assert cues==list(cue_table(c,key,'JP')) and len(tracks)==len(cues)
            print(key,'ticks',item['ticks'],'events',len(item['events']),'cues',len(cues),
                  'AMK keys',sum(len(t) for _,t in tracks),'shots',len(item['shots']),
                  'actors',[(slot,k,nux) for slot,k,nux,cls in cast(img,group,set(t[2] for t in cues))])

            scenes[key]=item
            row,camdata,castlist,classes,positions=render(img,acquire,pose,cam,key,item,stream)
            assert np.isfinite(camdata).all() and (camdata[:,12]>0).all(),key
            stream.flush()
            stream.seek(0)
            actors,flags=scene_face.timeline(key,len(lookup),item,castlist,classes,stream.read(),positions,{16:bank},actions,models,Counter())
            stream.seek(0,2)
            print('face',actors)
            for slot,used,intervals in actors:
                start=len(expressions);first=len(cuesall)
                expressions.extend(intervals)
                for a,b,vals in pack_track(sorted((tick,*tracks[k]) for k,tick,s,_,_ in cues if s==slot)):
                    cuesall.append((a,b,len(mouth),len(mouth)+len(vals)))
                    mouth.extend(vals)
                tables.append((used,start,len(expressions),first,len(cuesall)))
            tables.extend([(0,0,0,0,0)]*(2-len(actors)))
            assert len(actors)<=2 and set(x[2] for x in cues)<=set(castlist)
            lookup.append(row);views.append(camdata)
        table=stream.tell()
        cursor=table+7*8
        for eye in views:
            stream.write(struct.pack('<2I',cursor,len(eye)));cursor+=eye.nbytes
        for eye in views:stream.write(eye.tobytes())
        text=subtitles(cpk,scenes,stream)
        stream.seek(8);stream.write(struct.pack('<2I',table,text))
        for ref in lookup:stream.write(struct.pack('<4I',*ref))
    print('ZMV2 bytes',out.stat().st_size,'samples',sum(x[1] for x in lookup))
    assert len(mouth)<65536 and len(expressions)<65536
    with header.open('w',encoding='ascii',newline='\n') as h:
        h.write('/* Generated by pack_tutorial_movie.py. Cast in MOT order. */\n')
        for name,rows,n in [('Actor',tables,5),('Face',expressions,2),('AMK',cuesall,4)]:
            h.write('static const unsigned short tm%s[][%d]={\n'%(name,n))
            for row in rows:h.write('{'+','.join(str(int(v))for v in row)+'},\n')
            h.write('};\n')
        h.write('static const unsigned short tmKey[]={\n')
        for i in range(0,len(mouth),16):h.write(','.join(map(str,mouth[i:i+16]))+',\n')
        h.write('};\n')
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('cpk',type=Path)
    a.add_argument('--out',type=Path,default=Path('build/data/tutorial.mot'))
    a.add_argument('--header',type=Path,default=Path('vita/tutorial_drama.h'))
    p=a.parse_args();run(p.cpk,None,p.out,p.header)
