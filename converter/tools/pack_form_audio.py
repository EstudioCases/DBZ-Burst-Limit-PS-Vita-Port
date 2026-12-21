"""Restore PAL trans_para routing and CSB gains after pack_throw_audio.py."""
from pathlib import Path
import argparse, csv, os, struct
from battle_lips import convert as lips
from pack_basic_audio import Cpk, checked, read_base, sound, routes, pack_raw, tab, write, group, decl, fighters
from pack_versus import FORMS, BATTLE, read_actions, amb_records
from pack_battle import table_rows

def axis_values():
    return [20, 2020, 4020, 6020, 8020]

def control(raw,f,axis,wanted):
    # Evaluate all five form coordinates against the CSB's actual gain
    # graphs. These are digital selectors; reject a partial-gain crossfade.
    isaac,=[r for r in table_rows(raw)if r['name']=='ISAAC']
    out={'':(1<<FORMS[f])-1}
    for graph in table_rows(isaac['utf']):
        checked(graph['name']=='trans_para',graph['name'])
        tag=graph['ptname'].split('/')[-1]
        if tag not in wanted:continue
        curve,=table_rows(graph['grph'])
        checked(not curve['type']and curve['imin']==curve['omin']==0 and curve['imax']==curve['omax']==1,tag)
        pts=[(z['in'],z['out'])for z in table_rows(curve['points'])]
        mask=0
        for form,x in enumerate(axis[:FORMS[f]]):
            a=max(v for p,v in pts if p==max(k for k,_ in pts if k<=x))
            b=min(v for p,v in pts if p==min(k for k,_ in pts if k>=x))
            # Some unused FRZ controls contain a ramp at the base form.
            if a!=b:mask=-1;break
            checked(a in (0,10000),tag)
            mask|=(a==10000)<<form
        checked(out.setdefault(tag,mask)==mask,(f,tag))
    return out

def audio(a):
    if not a:return ()
    return tuple((e.frame,*e.words[:2])for e in a.events(7)if e.words[0]in(1,2,3))

def audit(root,src,arc,cache):
    # Compare authored ground/air rows. Follow-up reactions take the bank
    # of the technique owner even for the secondary (victim) animation.
    def table(name):
        with (src/'tests'/name).open(encoding='utf-8',newline='')as f:
            return list(csv.DictReader(f,delimiter='\t'))
    intro=table('ultimates.tsv');follow=table('ultimate_motion.tsv')
    diff=[];forms=[];audit=[]
    for i,f in enumerate(fighters):
        data=(cache/(f+'_!M0.amb')).read_bytes()if cache else arc.read(f'PAC/CMN/CH/BC{f}/BC{f}M0.AMB')
        banks={n:read_actions(v)for n,_,v in amb_records(data) if v[:4]==b'#BSK'}
        base=banks[4]
        for q in intro+follow:
            if q['actor']!=f or q.get('alternate')=='1':continue
            if 'role'in q:
                s,a=map(int,(q['action'],q['air_action']));role=int(q['role'])
            else:
                s=int(q['bsk']);role=-1
                a,=[int(y['bsk'])for y in intro if y['actor']==f and y['row']==q['row']and y['alternate']=='1']
            x,y=audio(base[s]),audio(base[a])
            audit.append((f,q['row'],role,s,a,int(x==y),x,y))
            if role==1:checked(not x and not y,(f,s,a))
        if f not in BATTLE:continue
        for n,b in sorted(banks.items()):
            if n==4:continue
            for k in (1260,1261,1262,1772,1773,1774):
                if k not in b or audio(b[k])==audio(base[k]):continue
                diff.append((f,n-4,k,audio(base[k]),audio(b[k])))
                for tick,j,c in audio(b[k]):
                    checked((j==1 and c in (12,13,57,72,84,85))or(j==3 and c in (64,68)),(f,n,k,tick,j,c))
                    forms.append((i,n-4,k,tick,j,c))
    checked(len(audit)==75 and len(diff)==8,(len(audit),len(diff)))
    tab(root/'tests/form_ultimates.tsv','actor row role ground air equal ground_events air_events',audit)
    tab(root/'tests/form_transform.tsv','actor form bsk default override',diff)
    print('Ultimate starts and continuations',len(audit),'air differs',sum(1-r[5]for r in audit),'transform overrides',len(diff))
    return forms

def pack(arc,src,root,scratch):
    for sub in ('vita','tests','build/data'):(root/sub).mkdir(parents=True,exist_ok=True)
    axis=axis_values()
    original=(src/'build/data/battle.nau').read_bytes()
    chunks=read_base(original);sizes=[];out=[]
    transform=audit(root,src,arc,scratch)
    selectors=[];takes=[];credits=[];common=[0]*136;local=[]
    added=0
    source=(src/'vita/battle_map.h').read_text('ascii')
    for n,bank in enumerate(chunks):
        i=(n-1)//3
        f='COMMON' if not n else fighters[i]
        l='CMN' if not n else ('CMN','US','JP')[(n-1)%3]
        kind='SE'if l=='CMN'else 'VOX'
        path=f'SOUND/CSB/{l}/BATTLE_{f}_{kind}.CSB'
        table=sound(arc,path)
        wanted={s for cid in bank for _,s,_ in routes(table,cid)}
        ctl=control(arc.read(path),f,axis,wanted)if kind=='VOX'and f in ('GOK','GHM','FRZ','CEL')else {'':1}
        header=[];body=bytearray()
        for cid,prev in sorted(bank.items()):
            rr=list(routes(table,cid))
            checked(rr and cid<160,(f,l,cid))
            entries=[];active=[]
            for idx,(r,route,gain) in enumerate(rr):
                rate=r['sfreq']
                checked(not r['stmflg'],r['name'])
                raw=pack_raw(r,None)
                if kind=='VOX':
                    checked(gain==(800 if l=='JP'or(f=='VGT' and cid==44)else 1000),(f,l,cid,gain))
                    checked(rate==22050 or (rate==48000 and gain==1000),(f,cid,rate))
                    checked(ctl[route]>0,(f,l,cid,route))
                    active.append(ctl[route])
                    if route:takes.append((f,l,cid,idx,route,hex(ctl[route]),gain,r['name']))
                else:
                    checked(len(rr)==1 and 0<gain<=1000 and (rate==44100 or(gain==1000 and rate==22050)),(f,cid,gain))
                    if not n:common[cid]=gain
                    elif gain!=1000:local.append((i,cid,gain))
                entries.append((rate,raw))
                credits.append((f,l,cid,idx,gain,rate,r['name']))
                header.append(struct.pack('<HHI',cid,rate,len(raw)))
                body.extend(raw)
            checked(all(t in entries for t in prev),('unknown original',f,l,cid))
            added+=len(entries)-len(prev)
            if len(set(active))>1:
                for form in range(FORMS[f]):
                    selected=[k for k,m in enumerate(active)if m>>form&1]
                    if not selected:
                        # terminal state cannot launch another transformation
                        checked(cid==64 and form==FORMS[f]-1,(f,l,cid,form))
                        continue
                    checked(selected==list(range(selected[0],selected[-1]+1)),(f,cid,form))
                    selectors.append((i,int(l=='JP'),cid,form,selected[0],len(selected)))
        checked(0<len(header)<=128,(f,l,len(header)))
        chunk=struct.pack('<I',len(header))+b''.join(header)+body
        sizes.append(len(chunk));out.append(chunk)
    checked(max(sizes[1:])<=786432 and sizes[0]<=1048576,sizes)
    checked(local==[(3,37,800)],local)
    checked(len(selectors)<256,len(selectors))
    total=struct.pack('<4s64I',b'BSE1',*sizes)+b''.join(out)
    tab(root/'tests/form_takes.tsv','code language cue take control mask gain path',takes)
    tab(root/'tests/form_selections.tsv','actor jp cue form first count',selectors)
    tab(root/'tests/form_sounds.tsv','actor language cue take gain rate path',credits)
    write(root/'vita/form_audio.h',[
      '/* Generated from PAL CSB ISAAC graphs and BSK form overrides. */',
      'static const unsigned short formCommonGain[136]='+group(common)+';',
      decl('unsigned short formLocalGain[][3]',local),
      'static const unsigned char formRouteBase[43]='+group([sum(2*t[0]+t[1]<i for t in selectors)for i in range(43)])+';',
      decl('unsigned char formRoute[][6]',selectors),
      decl('unsigned short formTransform[][6]',transform)])
    lips(arc,total,source,root/'vita/battle_lips.h',root/'tests/battle_lips.tsv',forms=True)
    path=root/'build/data/battle.nau';tmp=path.with_suffix('.tmp')
    tmp.write_bytes(total);os.replace(tmp,path)
    print('BSE1',len(total),'delta',len(total)-len(original),'max voice',max(sizes[1:]),'clips',len(credits),'added',added)
    print('ISAAC candidates',len(takes),'form routes',len(selectors),'common gains',sum(0<x<1000 for x in common),'actor gain',local)
    print('Mutually independent channels in mirror matches. No new files read during combat.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cpk',type=Path)
    p.add_argument('--root',type=Path,default=Path('.'));p.add_argument('--src',type=Path);p.add_argument('--scratch',type=Path)
    a=p.parse_args()
    pack(Cpk(a.cpk),a.src or a.root,a.root,a.scratch)
