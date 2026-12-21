"""Build the 7 PAL tutorial film stems, independently of dialogue.bin."""
from pathlib import Path
import tempfile,csv,argparse
from concurrent.futures import ThreadPoolExecutor
import drama_audio as d
import pack_dialogue as p
from pack_tutorial_voice import DRAMA

def run(cpk,dll,out,report):
    d.HERE=dll
    c=d.Cpk(cpk)
    st={k:d.Cpk(cpk.parent/f'STREAM_{k}.CPK')for k in ('US','JP')}
    lib=d.library()
    with out.open('wb') as f,ThreadPoolExecutor(2) as pool,report.open('w',encoding='utf8',newline='') as g:
        tab=csv.writer(g,delimiter='\t')
        f.write(p.HEADER.pack(b'BLD1',48000,7,512));f.write(bytes(7*24))
        offsets=[]
        for i,(name,_) in enumerate(DRAMA,1):
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)
                entries=[]
                for l in p.LANES:
                    bank=d.sound_bank(c.read(f'PAC/CMN/DR/{name}.AMB')) if l=='SE' else c.read(f'PAC/{l}/DR/VOX/DRAMA_{name}_VOX.CSB')
                    entries.append(d.stem(name,l,bank,st,lib,path,path/'lab.csb',tab))
                lengths,data=p.encode(path,name,pool)
                assert [e[0] for e in entries]==list(lengths)
                print(name,lengths,[e[2] for e in entries],len(data),flush=True)
                offsets.append(p.ENTRY.pack(i,f.tell(),len(data),*lengths));f.write(data)
        f.seek(16);f.write(b''.join(offsets))
    print(out,out.stat().st_size)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('cpk',type=Path);a.add_argument('--dll',type=Path,default=Path('tools'))
    a.add_argument('--out',type=Path,default=Path('build/data/tutorial_dub.nau'))
    a.add_argument('--report',type=Path,default=Path('tests/tutorial_dub.tsv'))
    p0=a.parse_args();run(p0.cpk,p0.dll.resolve(),p0.out,p0.report)
