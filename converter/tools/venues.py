"""Static PAL arenas and 13 views for selection. All work happens before packaging."""
from pathlib import Path
import argparse
from PIL import Image
from cpk import Cpk
from pack_stage import render
stages=[('BBPLNA',159),('BBLNDA',69),('BBRCKA',6),('BBCELA',176),
        ('BBPLMA',144),('BBLNEA',0),('BBRCLA',72),('BBCEMA',0),('BBNMCA',216),
        ('BBNMDA',0),('BBNMHA',0),('BBETHA',10),('BBETIA',216)]
root=Path(__file__).resolve().parents[1]
def main():
    args=argparse.ArgumentParser()
    args.add_argument('archive',type=Path)
    args.add_argument('--keep',action='store_true')
    args.add_argument('--sheet',type=Path)
    opts=args.parse_args()
    cpk=Cpk(opts.archive)
    dest=root/'build/data'
    dest.mkdir(parents=True,exist_ok=True)
    views=Image.new('RGBA',(1280,600))
    for j,(key,yaw) in enumerate(stages):
        name=dest/f'stage{j or ""}.rgba'
        if opts.keep and name.exists():
            img=Image.frombytes("RGBA",(1280,600),name.read_bytes())
        else:
            data=cpk.read(f"PAC/CMN/BG/{key}/{key}.NUX")
            img=render(data,yaw,3,terrain=key=='BBNMCA')
            name.write_bytes(img.tobytes())
        views.paste(img.resize((320,150),Image.Resampling.LANCZOS),(320*(j%4),150*(j//4)))
        print(j,key,yaw,flush=True)
    (dest/'venues.rgba').write_bytes(views.tobytes())
    if opts.sheet:views.save(opts.sheet)
if __name__=='__main__':main()
