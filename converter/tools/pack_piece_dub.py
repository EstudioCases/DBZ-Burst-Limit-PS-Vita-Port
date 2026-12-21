"""Build the 234 PAL in-battle scene stems, independently of dialogue.bin."""
from pathlib import Path
import tempfile,csv,argparse,os
from concurrent.futures import ThreadPoolExecutor
import drama_audio as d
from piece_extra import extra,additional,trailer
import pack_dialogue as p
from piece_script import Archive,picks,ROOT

def run(cpk,dll,out,report,tests,cache,pal):
    d.HERE=dll
    c=Archive(cpk,cache)
    rows=sorted(picks(tests),key=lambda q:q[1]);assert len(rows)==len(set(r[1] for r in rows))==234
    st={k:d.Cpk(cpk.parent/f'STREAM_{k}.CPK')for k in ('US','JP')}
    lib=d.library()
    ex=extra(c,tests,None,rows)
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as stage:
        final=Path(stage)/'piece.tmp'
        with final.open('wb') as f,ThreadPoolExecutor(3) as pool,report.open('w',encoding='utf8',newline='') as g:
            tab=csv.writer(g,delimiter='\t')
            f.write(p.HEADER.pack(b'BLD1',48000,234,512));f.write(bytes(234*24))
            offsets=[]
            for _,i,name,voice in rows:
                with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
                    path=Path(tmp)
                    entries=[]
                    for l in p.LANES:
                        bank=d.sound_bank(c.read(f'PAC/CMN/DR/{name}.AMB')) if l=='SE' else c.read(f'PAC/{l}/DR/VOX/DRAMA_{voice}_VOX.CSB')
                        entries.append(d.stem(name,l,bank,st,lib,path,path/'lab.csb',tab))
                        if name in ex and l!='SE':
                            n=additional(c,lib,path,name,l,ex[name],tab)
                            entries[-1]=(n,entries[-1][1],entries[-1][2]+len(ex[name]))
                    lengths,data=p.encode(path,name,pool)
                    assert [e[0] for e in entries]==list(lengths)
                    print(name,lengths,[e[2] for e in entries],len(data),flush=True)
                    offsets.append(p.ENTRY.pack(i,f.tell(),len(data),*lengths));f.write(data)
            f.write(trailer(c,tests,st,rows,tab))
            f.seek(16);f.write(b''.join(offsets))
        os.replace(final,out)
    print(out,out.stat().st_size)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('cpk',type=Path);a.add_argument('--dll',type=Path,default=Path('tools'))
    a.add_argument('--out',type=Path,default=Path('build/pieces/piece_dub.nau'))
    a.add_argument('--report',type=Path,default=Path('tests/piece_dub.tsv'))
    a.add_argument('--tests',type=Path,default=ROOT/'tests');a.add_argument('--cache',type=Path)

    p0=a.parse_args();run(p0.cpk,p0.dll.resolve(),p0.out,p0.report,p0.tests,p0.cache,None)
