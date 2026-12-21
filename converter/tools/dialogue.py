"""Read the PAL story table, DR SPX and local NFX. All event times use 60 Hz."""
from catalogue import lookup
import argparse, json, re
from pathlib import Path
from struct import unpack_from as u

LANG = ('SP', 'UK', 'DU', 'FR', 'IT')
END = bytes.fromhex('1210400b76')

def entries():
    yield from lookup('chapters')

def title_table(t):
    n=u('>I',t)[0]
    off=u('>'+str(n)+'I',t,4)
    texts=[]
    for i,j in zip(off,off[1:]+(len(t),)):
        if not (i<=j-4 and t[j-4:j]==bytes.fromhex('21000000')):
            raise ValueError('NFX terminator')
        texts.append(t[i:j-4].decode('utf-16-be'))
    return texts

def subtitles(v, texts, ticks):
    v=v[0x24:v.index(END,0x24)+5]
    if v[:6]!=bytes.fromhex('1310400b0130') or v[10:13]!=bytes.fromhex('027302'):
        raise ValueError('SPX track')
    p=13
    elapsed=0
    events=[]
    while v[p:]!=b'\x95'+END:
        if v[p]==8 and v[p+1] in (0x10,0x20,0x30):
            n=1<<((v[p+1]>>4)-1)
            if v[p+2+n:p+4+n]==bytes.fromhex('0130') and v[p+n+8:p+n+15]==bytes.fromhex('0273021210040b'):
                elapsed+=int.from_bytes(v[p+2:p+2+n],'little')
                p+=n+15
                continue
        if events:
            events[-1]['end']=min(elapsed,events[-1]['end'])
        if v[p:p+5]==bytes.fromhex('0810000810') and v[p+6:p+17]==bytes.fromhex('012022020280021210080b'):
            slot=v[p+5]
            events.append(dict(start=elapsed,end=ticks,id=slot,offset=p+36,texts={l:ts[slot] for l,ts in texts.items()}))
            p+=17
        elif v[p:p+7]==bytes.fromhex('01202302028002'):
            p+=7
        else:
            raise ValueError('SPX subtitle '+hex(p+36))
    return events

# SPX literal pushes and stack arguments. For a call with seven parameters,
# before any pushes 0x5C reads arg0, 0x58 arg1 etc. Each push adds 4.
CALL=re.compile(rb'((?:[\x08\x09](?:\x10.|\x20..|\x30....|\x5b.))*)\x01(?:\x10(.)|\x20(..)|\x30(....))\x02([\x80\x73])\x02',re.S)
GUARD=re.compile(rb'\x08\x5b(.)\x08\x10(.)\x0a\x01\x0a\x00\x13\x01\x00\x51\x00\x33\x00\x08\x00\x0a\x00\x01\x30(....)\x02\x72\x00\x02',re.S)

def calls(v,start,end,params=()):
    for r in CALL.finditer(v,start,end):
        q=r[1]
        args=[]
        while q:
            if q[1]==0x5b:
                j=(0x5c-q[2])//4+len(args)
                args.append(params[j] if 0<=j<len(params) else None)
                q=q[3:]
            else:
                n=1<<((q[1]>>4)-1)
                args.append(int.from_bytes(q[2:2+n],'little',signed=True) if q[0]==8 else u('<f',q,2)[0])
                q=q[2+n:]
        yield r.start(),int.from_bytes(b''.join(g or b'' for g in r.groups()[1:4]),'little'),args

def shots(v):
    wait=u('<I',v,42)[0]-102
    body=list(calls(v,36,wait+36))
    length,= [a[0]-60 for p,op,a in body if op==0x227]
    out=[]
    t=0
    new=True
    active=False
    def open_shot(p):
        nonlocal new
        if not out or (new and t!=out[-1]['start']):
            if out:
                out[-1]['end']=t
            out.append(dict(start=t,end=length,offset=p,camera=[],op=0,clips=[],commands=[],conditional=[]))
        new=False
        return out[-1]
    def apply(p,op,args,cond=()):
        nonlocal new,t
        if op==wait and args:
            t+=args[0]
            return
        if op not in (0x88,0x93,0x1a,0x44,0x10,0x11,0x14,0x1f1,0x202):return
        if op in (0x88,0x93) and out and out[-1]['op'] and t>out[-1]['start']:
            new=True
        s=open_shot(p)
        if cond:
            s['conditional'].append(dict(at=t,offset=p,op=op,args=args,conditions=cond))
            return
        if op in (0x88,0x93) and not s['op']:
            s.update(op=op,camera=args)
        if op==0x1a and len(args)==3 and None not in args:
            s['clips'].append(args)
        s['commands'].append(dict(at=t,offset=p,op=op,args=args))
    for p,op,a in body:
        if op==wait+0x2d4:
            active=True
            new=True
        elif op==wait+0x2de:
            active=False
        elif active:
            if op>wait+0x600 and len(a)==7:
                lo=op+36
                hi=v.index(END,lo)
                if v[lo:lo+4]!=bytes.fromhex('1310400b'):
                    raise ValueError('SPX helper')
                checks=[(g.end(),u('<I',g[3])[0]+36,g[1][0],g[2][0]) for g in GUARD.finditer(v,lo,hi)]
                for b,sub,z in calls(v,lo,hi,a):
                    guards=[(slot,val) for left,right,slot,val in checks if left<=b<right]
                    if any(0x44<=slot<=0x5c and a[(0x5c-slot)//4]!=val for slot,val in guards):
                        continue
                    if sub==wait+0x2d4:new=True
                    apply(b,sub,z,[(s,x) for s,x in guards if not 0x44<=s<=0x5c])
            else:
                apply(p,op,a)
    if t!=length:raise ValueError(('SPX duration',t,length))
    return t,[s for s in out if s['end']>s['start']]

def motion_banks(amb):
    # The common BSK with tag 4 has direct entries indexed by script ID.
    start=next(o for i in range(u('>I',amb,16)[0])
               for o,sz,typ,tag in [u('>4I',amb,32+i*16)]
               if tag>>16==4 and amb[o:o+4]==b'#BSK')
    n=u('>I',amb,start+16)[0]
    entries={}
    for i,offset in enumerate(u('>'+str(n)+'I',amb,start+32)):
        if offset:
            slot,bank=u('>2H',amb,start+offset)
            entries[i] = dict(bank=bank,index=slot)
    return entries

def read_scene(name,archive,cache,banks):
    def source(ext,read):
        file=cache/(name+'.'+ext) if cache else None
        if file and file.exists():return file.read_bytes()
        data=read()
        if file:file.write_bytes(data)
        return data
    def script():
        amb=archive.read('PAC/CMN/DR/'+name+'.AMB')
        offset,size,tag=u('>3I',amb,32)
        if tag!=8:raise ValueError('missing SPX '+name)
        return amb[offset:offset+size]
    def nfx(lang):
        blob=archive.read('PAC/'+lang+'/DR/NFX/'+name+'.NFX')
        return blob[u('>I',blob,12)[0]:]
    v=source('spx',script)
    texts={l:title_table(source(l,lambda:nfx(l))) for l in LANG}
    ticks,plans=shots(v)
    ids=sorted({q['args'][2] for s in plans for q in s['commands']+s['conditional']
                if q['op']==0x1a and len(q['args'])==3 and None not in q['args']})
    motions={i:banks[i] for i in ids}
    return dict(ticks=ticks,events=subtitles(v,texts,ticks),shots=plans,motions=motions)

def main():
    parser=argparse.ArgumentParser(description=__doc__)

    parser.add_argument('--archive',type=Path)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--out',type=Path,default=Path('tests/dialogue.json'))
    args=parser.parse_args()
    archive=None
    if args.archive:
        from cpk import Cpk
        archive=Cpk(args.archive)
    if args.cache:args.cache.mkdir(parents=True,exist_ok=True)
    bcc= (args.cache/'BCCMN.AMB.raw') if args.cache else None
    if bcc and bcc.exists():
        banks=motion_banks(bcc.read_bytes())
    else:
        blob=archive.read('PAC/CMN/CH/BCCMN/BCCMN.AMB')
        banks=motion_banks(blob)
        if bcc:bcc.write_bytes(blob)
    data={}
    for episode,phase,key in entries():
        try:
            data[key]=dict(episode=episode,phase=phase,**read_scene(key,archive,args.cache,banks))
        except Exception as e:
            raise ValueError(key) from e
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding='utf-8')
    print(len(data),'scenes',sum(len(r['events']) for r in data.values()),'text cues',sum(len(r['shots']) for r in data.values()),'segments')

if __name__=='__main__':main()
