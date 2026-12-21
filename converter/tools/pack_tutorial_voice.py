"""Pack PAL bank 14 cue streams and script positions without resampling or transcoding."""
from catalogue import lookup
import argparse, csv, hashlib, io, struct
from pathlib import Path
from cpk import Cpk,utf_rows
from pack_battle import checked,compress
from drama_lips import cue_table,read_amk

LESSONS=(0,21,28,42,60,71,80,92,108,120,158,179,193)
STEPS=(1,2,4,9,14,16,17,19,21,22,29,32,33)
# The chapter cut scenes use their own CUE ids. A single tutorial subtitle may
# cover two consecutive cutscene utterances. No AMK data is inferred for it.
DRAMA=(
    ('T01_001',(0,1,2,3,4,4,5,6)),
    ('T01_201',(68,69,70)),
    ('T02_001',(71,72,72,73,74,74,75,76,77)),
    ('T02_201',(102,103,104,105,106,107)),
    ('T03_001',(108,109,110,110,111)),
    ('T03_101',(255,)),
    ('T03_201',(190,191,191,192)))


def bank(c,speech):
    pieces=[];report=io.StringIO()
    w=csv.writer(report,delimiter='\t',lineterminator='\n')
    w.writerow(['language','line','lesson','cue','side','place','BSK','drama','script','name','stream','frequency','samples','bytes','SHA256'])
    for lang in ('US','JP'):
        stream=Cpk(c.path.parent/('STREAM_'+lang+'.CPK'))
        for lesson,(first,end) in enumerate(zip(LESSONS,LESSONS[1:]),1):
            filename=f'SOUND/CSB/{lang}/TUTORIAL_{lesson:02}_VOX.CSB'
            tab={r['name']:utf_rows(r['utf'])for r in utf_rows(c.read(filename)) if r.get('utf')}
            entries={r['id']:r for r in tab['CUE']}
            nodes={r['synname']:r for r in tab['SYNTH']}
            sounds={r['name']:r for r in tab['SOUND_ELEMENT']}
            checked(len(entries)==len(tab['CUE'])==end-first and set(entries)==set(range(end-first)),filename)
            for line in range(first,end):
                cue=line-first
                row=entries[cue];node=nodes[row['synth']];item=sounds[node['lnkname']]
                checked((node['syntype'],node['cmplxtype'],node['volume'],node['dlytim'],node['pitch'])==(0,0,1000,0,0),node)
                checked((item['sfreq'],item['stmflg'],item['nch'])==(22050,1,1),item['name'])
                aax=stream.read(item['name'])
                raw=compress(dict(item,stmflg=0,data=aax))
                checked(len(raw)<=163840,len(raw))
                side,place,bsk,flags,drama,motion,pc=speech[line]
                w.writerow([lang,line,lesson,cue,side,place,bsk,drama,f'{pc:08X}',row['name'],item['name'],item['sfreq'],item['nsmpl'],len(raw),hashlib.sha256(raw).hexdigest()])
                pieces.append(raw)
    size=8+4*(len(pieces)+1)
    offsets=[size]
    for part in pieces:offsets.append(offsets[-1]+len(part))
    out=struct.pack('<4sI387I',b'TUV1',offsets[-1],*offsets)+b''.join(pieces)
    return out,report.getvalue().encode('utf-8')
def main():
    a=argparse.ArgumentParser()
    a.add_argument('cpk',type=Path)
    args=a.parse_args()
    speech=[row+[0] for row in lookup('lessons')]
    assert len(speech)==193
    data,_=bank(Cpk(args.cpk),speech)
    Path('build/data/tutorial.nau').write_bytes(data)
    # The pose baker only needs the original lesson gestures by actor.
    rows=['{'+','.join(map(str,row[:5]))+'},' for row in speech]
    Path('vita/tutorial_speech.h').write_text('bl_tut_speech[193]={\n'+'\n'.join(rows)+'\n};\n','ascii')
    print('Tutorial',len(speech),'lines')
if __name__=='__main__':main()
