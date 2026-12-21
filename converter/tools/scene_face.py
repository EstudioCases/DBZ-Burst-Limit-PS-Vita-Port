"""PAL story Face tracks. Run after faces.py, dialogue.py, drama_direct.py"""
import argparse
import csv
import json
import struct
from collections import Counter
from pathlib import Path
from scene_light import cast_table, require, Cpk, np, amb_records, shared_bank, effective_clips
from animation import read_actions, MotionBank
from faces import DRAMA_FACE
ROOT=Path(__file__).resolve().parents[1]

def bsk_keys(action):
    # 821B5E08 resets the action state via 821B5330, including +1BC.
    # 821B5A50 applies selector 2 when key.frame <= (int)actor[774].
    # 821AAA24 copies the signed byte to +832. 82182B68 draws FaceNN.
    out=[(e.frame,e.words[1]) for e in action.events(6) if e.words[0]==2]
    require(all(i[0]<=j[0] for i,j in zip(out,out[1:])),action.slot)
    if any(f for f,v in out):
        speed=[(e.frame,e.words[0]) for e in action.events(4)]
        require(speed==[(0,0x3f000000)],(action.slot,speed))
    # 821AA8AC gates the random blink timer with bit 5 of BSK flags.
    # No selected story action sets it. Never fabricate random blinks.
    require(not any(e.words[0]&32 for e in action.events(5)),action.slot)
    return out

def load_models(model_file,face_file):
    models={}
    with model_file.open(encoding='ascii') as f,face_file.open('rb') as binary:
        offsets=struct.unpack('<59I',binary.read(236))
        require(offsets[0]==236 and offsets[-1]==face_file.stat().st_size,face_file)
        for row in csv.DictReader(f,delimiter='\t'):
            stem=row['name']+row['code']
            ix=int(row['model'])
            binary.seek(offsets[ix])
            h=struct.unpack('<24I',binary.read(96))
            require(96+h[5]+2048*h[6]+h[23]==offsets[ix+1]-offsets[ix],stem)
            lookup={0:0}
            for expr in range(1,9):
                if h[5+2*expr]:
                    lookup[DRAMA_FACE.get(stem,8) if expr==8 else expr]=expr
            if stem in DRAMA_FACE:require(DRAMA_FACE[stem] in lookup,(stem,'regenerate faces.bin'))
            models[stem]=lookup
    return models


TAIL="""
static unsigned bl_scene_slot(unsigned scene,unsigned castIndex){
    return scene<108 && castIndex<4 ? bl_scene_faces[scene][castIndex].slot : 255u;
}
static int bl_scene_has_face(unsigned scene,unsigned castIndex){
    return scene<108 && castIndex<4 && bl_scene_faces[scene][castIndex].used;
}
static unsigned bl_scene_face(unsigned scene,unsigned tick,unsigned castIndex){
    const BLSceneFaceRef *r;
    unsigned lo,hi,mid;
    if(scene>=108 || castIndex>=4)return 0;
    r=&bl_scene_faces[scene][castIndex];
    lo=r->first;
    hi=lo+r->count;
    while(lo<hi){
        mid=(lo+hi)>>1;
        if(bl_scene_face_keys[mid].tick<=tick)lo=mid+1;
        else hi=mid;
    }
    return lo==r->first ? 0u : bl_scene_face_keys[lo-1].face;
}
#endif
"""




def timeline(key,idx,item,cast,classes,mot,positions,banks,actions,models,counts):
    n=len(positions)
    lines=[]
    labels=['BC'+a['code']+format(a['form'],'03d') for a in cast.values()]
    schedules={slot:[] for slot in cast}
    # Exactly the 30 Hz MOT sampling clock. A shot cannot emit a new
    # motion after its final MOT sample, even on an odd final script tick.
    for shot in item['shots']:
        for c in effective_clips(shot,classes):
            slot,flag,num=c['args']
            sample=(c['at']+1)//2
            if sample>=(shot['end']+1)//2:
                counts['past_shot']+=1
                continue
            schedules[slot].append((sample,c['at'],flag,num,c['offset']))
    vis=np.fromiter((struct.unpack_from('<I',mot,int(p)+16)[0] for p in positions),np.uint8,count=n)
    actors=[]
    for slot,a in cast.items():
        ci=a['i']
        stem=labels[ci]
        face=np.zeros(n,'u1')
        marks=schedules[slot]
        for k,(start,t0,flags,num,offset) in enumerate(marks):
            end=marks[k+1][0] if k+1<len(marks) else n
            motion=item['motions'][str(num)]
            action=actions[num]
            require((action.bank,action.motion)==(motion['bank'],motion['index']),(num,motion))
            frames=banks[action.bank].entries[action.motion][0]
            raw=bsk_keys(action)
            counts['motions']+=1
            if not raw:continue
            cycle=np.zeros(frames,'u1')
            counts['keys']+=len(raw)
            for frame,code in raw:
                require(code in models[stem],(key,slot,stem,num,frame,code))
                if code>8:counts['extra_keys']+=1
                if code==1:counts['blink_keys']+=1
                cycle[frame:]=models[stem][code]
                lines.append((idx,key,ci,slot,stem,t0,offset,num,frame,frames,code,models[stem][code]))
            if start==end:continue
            if flags&8:
                face[start:end]=np.resize(cycle,end-start)
            else:
                face[start:end]=cycle[np.minimum(np.arange(end-start),frames-1)]
        visible=(vis & (1<<ci))!=0
        present=(face!=0)&visible
        counts['nonzero_visible_samples']+=int(present.sum())
        counts['actor_samples']+=int(visible.sum())
        # Retain exact authored state even during hidden intervals. has_face
        # only tests whether a model actually needs loading for visible draws.
        changes=np.flatnonzero(face!=np.r_[np.uint8(0),face[:-1]])
        timeline=[(2*int(f),int(face[f])) for f in changes]
        for tick,value in timeline:
            require(tick<65536 and 0<=value<=8,(key,tick,value))
        require(len(timeline)<256,key)
        actors.append((slot,bool(present.any()),timeline))
    return actors,lines
