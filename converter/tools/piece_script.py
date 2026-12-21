"""Read the PAL director ST and NFX timing for the 234 Chronicle scene triggers."""
import csv,json,struct,argparse
from pathlib import Path
from cpk import Cpk
import dialogue as dr
ROOT=Path(__file__).resolve().parents[1]
LANG=dr.LANG
def picks(tests):
    values=list(csv.DictReader((tests/'drama_gate.tsv').open(encoding='utf-8-sig'),delimiter='\t'))
    story=list(csv.DictReader((tests/'story.tsv').open(encoding='utf-8-sig'),delimiter='\t'))
    assert len(values)==240 and len(story)==54
    for i,r in enumerate(values):
        n=int(r['id'])
        group,v=divmod(n,100000)
        if group==6:continue
        name=f'{"SFC"[group-1]}{v//1000:02d}_{v%1000:03d}'
        voice=name
        if n in (312101,313101):
            voice+='_'+story[int(r['episode'])-1]['p2_code']
        yield i,n,name,voice
class Archive:
    def __init__(self,path,cache=None):
        self.c=Cpk(path);self.cache=cache
    def read(self,name):
        if self.cache and (self.cache/name).is_file():
            d=(self.cache/name).read_bytes()
            if d:return d
        return self.c.read(name)
def script(c,name):
    a=c.read('PAC/CMN/DR/'+name+'.AMB')
    off,size,tag=struct.unpack_from('>3I',a,32)
    assert tag==8
    return a[off:off+size]
def tables(c,voice):
    d={}
    for l in LANG:
        t=c.read(f'PAC/{l}/DR/NFX/{voice}.NFX')
        d[l]=dr.title_table(t[struct.unpack_from('>I',t,12)[0]:])
    return d
def duration(s):
    end=struct.unpack_from('<I',s,42)[0]-102+36
    n,=[a[0]-60 for p,op,a in dr.calls(s,36,end) if op==0x227]
    return n
def convert(c,tests,out):
    scenes={}
    for i,n,k,v in picks(tests):
        try:
            s=script(c,k);t=duration(s);tables_=tables(c,v)
            # C05_104 requests sentinel row 2 on tick 370, the instant
            # the script terminates. There are exactly two NFX strings.
            indexed=dr.subtitles(s,{"idx":range(256)},t)
            events=[]
            for e in indexed:
                if e['start']==e['end']==t:continue
                assert 0<=e['start']<e['end']<=t
                e['texts']={l:q[e['id']] for l,q in tables_.items()}
                events.append(e)
            scenes[str(n)]=dict(index=i,scene=k,speaker=v,ticks=t,events=events)
        except Exception as e:
            print('ERROR',n,v,repr(e),flush=True)
    print('Scenes',len(scenes),'cues',sum(len(q['events'])for q in scenes.values()))
    out.write_text(json.dumps(scenes,ensure_ascii=False,indent=2),encoding='utf8')
    assert len(scenes)==234
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('cpk',type=Path);a.add_argument('--cache',type=Path)
    a.add_argument('--tests',type=Path,default=ROOT/'tests');a.add_argument('--out',type=Path,default=ROOT/'tests/piece_dialogue.json')
    opts=a.parse_args();convert(Archive(opts.cpk,opts.cache),opts.tests,opts.out)
