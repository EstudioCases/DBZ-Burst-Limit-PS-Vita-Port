"""Sample the authored eye channels for all 108 story scenes."""
from pathlib import Path
import numpy as np
from mesh import amb_records
from shared_motion import shared_bank
from animation import MotionBank,read_actions
from cpk import Cpk
import struct
from scene_face import cast_table,effective_clips,load_models,bsk_keys
import json
def actors(root,archive,image,extract,table):
    img=None
    cpk=Cpk(archive)
    models=load_models(root/'tests/models.tsv',root/'build/data/faces.bin')
    codes={r['name']+r['code']:int(r['model']) for r in table(root,'models.tsv')}
    actions=read_actions(cpk.read('PAC/CMN/CH/BCCMN/BCCMN.AMB'),4)
    common=shared_bank(cpk)
    sources=[np.memmap(root/'build/data'/f,'u1',mode='r')for f in ('shared.mot','scenes.mot')]
    extra={}
    motions={}
    for key,item in json.loads((root/'tests/dialogue.json').read_text('utf8')).items():
        idx=2*(item['episode']-1)+(item['phase']=='post')
        local=any(x['bank']!=16 for x in item['motions'].values())
        banks={16:common}
        if local:
            banks.update({k-1000:MotionBank(bytes(b)) for k,kind,b in
                          amb_records(cpk.read('PAC/CMN/DR/'+key+'.AMB')) if kind==3})
        mot=sources[local]
        cast,classes,positions=cast_table(img,item,idx,mot)
        n=len(positions)
        schedules={slot:[] for slot in cast}
        for shot in item['shots']:
            for c in effective_clips(shot,classes):
                slot,flag,num=c['args']
                sample=(c['at']+1)//2
                if sample<(shot['end']+1)//2:schedules[slot].append((sample,flag,num))
        vis=np.fromiter((struct.unpack_from('<I',mot,int(p)+16)[0] for p in positions),np.uint8,count=n)
        for slot,a in cast.items():
            ci=a['i']
            stem='BC'+a['code']+format(a['form'],'03d')
            model=codes[stem]
            present=(vis & (1<<ci))!=0
            expr=np.zeros(n,'u1')
            vals=np.zeros((n,4),int)
            marks=schedules[slot]
            for k,(start,flags,num) in enumerate(marks):
                end=marks[k+1][0] if k+1<len(marks) else n
                action=actions[num]
                motion=item['motions'][str(num)]
                assert (action.bank,action.motion)==(motion['bank'],motion['index'])
                name=key if action.bank!=16 else 'DR',action.bank,action.motion
                if name not in motions:motions[name]=extract(banks[action.bank],action.motion)
                v=motions[name]
                face=np.zeros(len(v),'u1')
                for t,code in bsk_keys(action):face[t:]=models[stem][code]
                if start>=end: continue
                times=np.arange(len(expr[start:end]))
                ix=times%len(v) if flags&8 else np.minimum(times,len(v)-1)
                vals[start:end]=v[ix]
                expr[start:end]=face[ix]
            extra[model,idx*4+ci]=(vals,expr,present)
    return extra

def schedule(extra,bounds,nv,out):
    # Allocate immutable disjoint slices of the two fighter pages per frame.
    # A missing/different eye mesh skips the update without shifting addresses
    # already reserved for the other actors, including a third/fourth actor.
    entries=[];keys={};index=[0];samples=[(0,0,0,0,0)]
    high=live=alts=sim3=total=0
    cast={q:(m,v,e,p) for (m,q),(v,e,p) in extra.items()}
    for scene in range(108):
        n=len(cast[4*scene][1])
        used=np.zeros(n,int);slots=np.zeros(n,int)
        for q in range(4*scene,4*scene+4):
            if q in cast:
                model,vals,expr,visible=cast[q]
                total+=int(visible.sum())
                active=np.zeros(n,bool)
                for ex in map(int,np.unique(expr)):
                    on=visible&(expr==ex)
                    for i in [0,1]:
                        if (model,ex,i) in bounds:
                            active|=on&np.any(vals[:,2*i:2*i+2]!=0,axis=1)
                vals[~active]=0
                live+=int(active.sum())
                alts+=int((active&(expr>0)).sum())
                slots+=active
                change=np.zeros((n,3),np.int32)
                for j in np.flatnonzero(active):
                    ex=int(expr[j])
                    key=(*map(int,vals[j]),ex)
                    if key not in keys:
                        keys[key]=len(samples);samples.append(key)
                    off=int(used[j])
                    assert off%4==0
                    change[j]=(keys[key],off,model)
                    used[j]+=(nv[9*model+ex]+3)&~3
                starts=np.flatnonzero(np.any(np.diff(change,axis=0,prepend=np.zeros((1,3),int)),axis=1))
                for j in starts:
                    entries.append((j,*change[j]))
            index.append(len(entries))
        sim3+=int((slots>=3).sum())
        high=max(high,int(used.max()))
    assert high<=2*9968 and max(index)<65536 and len(samples)<65536
    print(f'SPX: {len(extra)} cast, {total} visible, {live} active, {alts} alternate, {sim3} three eyes actors, {high}/19936 vertices, {len(entries)} changes, {len(samples)} keys')
    with (out/'vita/gaze_story.h').open('w',encoding='ascii') as f:
        f.write('/* Generated with tools/gaze.py from supplied PAL AMM and SPX. */\n')
        f.write('static const unsigned short gaze_story_dir[433]={'+','.join(map(str,index))+'};\n')
        f.write('static const struct {unsigned short sample,key,offset,model;} gaze_story_run[]={\n')
        f.writelines('{%d,%d,%d,%d},\n'%r for r in entries)
        f.write('};\nstatic const short gaze_story_data[][5]={\n')
        f.writelines('{%d,%d,%d,%d,%d},\n'%r for r in samples)
        f.write('};\n')
