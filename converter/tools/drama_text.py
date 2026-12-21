"""Bake original PAL subtitle runs, dialog timings and native font glyphs."""
from pathlib import Path
import struct,json,csv,argparse
from PIL import Image
from ui import Cpk,OutlinedFont
ROOT=Path(__file__).resolve().parents[1]
LANG=('SP','UK','DU','FR','IT')
def run(archive,scene_file,dest):
    font=OutlinedFont(Cpk(archive),40)
    pages={s.gid:s.pixels() for s in font.bank}
    scenes=json.loads(scene_file.read_text('utf8'))
    chars=sorted(set(''.join(val for j in scenes.values() for cue in j['events'] for val in cue['texts'].values()))-{' ','\n'})
    atlas=Image.new('RGBA',(512,512))
    assert len(chars)<144
    for i,c in enumerate(chars):
        glyph=font.glyphs[c]
        atlas.paste(pages[glyph.gid].crop(glyph.uv),(i%12*42+1,i//12*42+1))
    with dest.open('wb') as f:
        f.write(struct.pack('<4s3I',b'ZTX1',108,len(chars),5));f.write(atlas.tobytes());f.write(bytes(108*8))
        offsets=[]
        for episode in range(1,55):
            for phase in ('pre','post'):
                item,=[j for j in scenes.values() if j['episode']==episode and j['phase']==phase]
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
        f.seek(16+512*512*4)
        for val in offsets:f.write(struct.pack('<2I',*val))
    print(len(scenes),sum(len(s['events']) for s in scenes.values()),len(chars),dest.stat().st_size)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('cpk',type=Path)
    ap.add_argument('--json',type=Path,default=ROOT/'tests/dialogue.json')
    ap.add_argument('--out',type=Path,default=ROOT/'build/data/lines.zstx')
    args=ap.parse_args()
    run(args.cpk,args.json,args.out)
