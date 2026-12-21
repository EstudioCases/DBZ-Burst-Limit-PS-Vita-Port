"""Convert only the AIX selections seen in PAL battle tables or story scripts."""
from pathlib import Path
import argparse, csv, ctypes as C, os, re, struct, sys, tempfile
HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path.insert(0,str(PROJECT/'tools'))
from cpk import Cpk
from pack_menu_audio import encode
from story import STAGES
SCENES=[f'{l}{n:02d}_{t:03d}' for l,m in zip("SFC",(9,20,25)) for n in range(1,m+1) for t in (1,201)]


def check(ok,why):
    if not ok:raise ValueError(why)

def pack(ids,afs):
    lib=C.CDLL(str(HERE/'palbgm.dll'))
    lib.bl_bgm_open.argtypes=[C.c_char_p,C.c_uint,C.c_int]
    lib.bl_bgm_open.restype=C.c_void_p
    lib.bl_bgm_close.argtypes=[C.c_void_p]
    lib.bl_bgm_close.restype=None
    lib.bl_bgm_read.argtypes=[C.c_void_p,C.c_void_p,C.c_int,C.c_int]
    tmp=HERE/'pal_bgm.part'
    with tempfile.TemporaryDirectory(dir=HERE)as work,tmp.open('wb')as out,afs.open('rb') as src:
        head=bytearray(1024)
        struct.pack_into('<4s3I',head,0,b'BGM1',48000,37,len(ids))
        out.write(head)
        check(src.read(8)==b'AFS\0%\0\0\0','BGM.AFS')
        for track in ids:
            src.seek(8+track*8)
            offset,size=struct.unpack('<2I',src.read(8))
            src.seek(offset);h=src.read(80)
            check(h[:4]==b'AIXF'and struct.unpack_from('>H',h,24)[0]==3,'AIX')
            counts=[struct.unpack_from('>I',h,q)[0]for q in (40,56)]
            check(all(struct.unpack_from('>I',h,q)[0]==48000 for q in (44,60)),'48k')
            stream=lib.bl_bgm_open(os.fsencode(afs),track,0)
            check(stream,'open '+str(track))
            pos=out.tell()
            try:
                for n in counts:
                    check(0<n<=48000*600,'segment')
                    pcm=(C.c_int16*(n*2))()
                    check(lib.bl_bgm_read(stream,pcm,n,2)==n,'AIX decode')
                    out.write(encode(bytes(pcm),Path(work),n))
            finally:lib.bl_bgm_close(stream)
            print('AFS',track,'frames',*counts,'offset',pos,'bytes',out.tell()-pos,flush=True)
            struct.pack_into('<3I',head,16+12*track,pos,*counts)
        check(out.tell()<300000000,'bank too large')
        out.seek(0);out.write(head)
    tmp.replace(PROJECT/'build/data/pal_bgm.nau')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,required=True)
    opt=parser.parse_args()
    ids=[4,5,6,7,8,9,10,11,14,15,16,17,18,20,21,22,23,24,29,30,31,36]
    print('Tracks',ids,flush=True)
    pack(ids,opt.root/'SOUND/ADX/BGM.AFS')
if __name__=='__main__':main()
