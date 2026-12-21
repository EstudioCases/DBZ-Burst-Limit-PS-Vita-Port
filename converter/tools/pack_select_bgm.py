"""Pack PAL character, trial, room and episode music without changing pal_bgm.nau."""
import argparse, ctypes as C, os, struct, tempfile
from pathlib import Path
from pack_menu_audio import encode
HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
# command, basename, caller, li r3 command, AIX intro frames, loop frames
COMMANDS=((2,'SBGM_03',0,0,377800,4599784),
          (3,'SBGM_04',0,0,164897,4984798),
          (4,'SBGM_05',0,0,704657,5004553),
          (35,'SBGM_06',0,0,278320,1084096))

def check(ok,why):
    if not ok: raise ValueError(why)

def pack(afs,dll,output):
    lib=C.CDLL(str(dll.resolve()))
    lib.bl_bgm_open.argtypes=[C.c_char_p,C.c_uint,C.c_int]
    lib.bl_bgm_open.restype=C.c_void_p
    lib.bl_bgm_close.argtypes=[C.c_void_p]
    lib.bl_bgm_close.restype=None
    lib.bl_bgm_read.argtypes=[C.c_void_p,C.c_void_p,C.c_int,C.c_int]
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        temp=Path(tmp)/'select.part'
        with afs.open('rb') as src, temp.open('wb') as out:
            check(src.read(8)==b'AFS\0%\0\0\0','BGM.AFS')
            head=bytearray(1024)
            struct.pack_into('<4s3I',head,0,b'BGM1',48000,37,len(COMMANDS))
            out.write(head)
            for cmd,basename,call,li,intro,loop in COMMANDS:
                i=cmd-1
                name=basename+'.AIX'
                src.seek(8+8*i)
                src.seek(struct.unpack('<I',src.read(4))[0])
                raw=src.read(80)
                check(raw[:4]==b'AIXF' and struct.unpack_from('>H',raw,24)[0]==3
                      and struct.unpack_from('>2I',raw,40)==(intro,48000)
                      and struct.unpack_from('>2I',raw,56)==(loop,48000),name)
                stream=lib.bl_bgm_open(os.fsencode(afs),i,0)
                check(stream,'open '+name)
                pos=out.tell()
                struct.pack_into('<3I',head,16+12*i,pos,intro,loop)
                try:
                    for n in (intro,loop):
                        pcm=(C.c_int16*(n*2))()
                        check(lib.bl_bgm_read(stream,pcm,n,2)==n,'AIX '+name)
                        out.write(encode(bytes(pcm),Path(tmp),n))
                        del pcm
                finally: lib.bl_bgm_close(stream)
                print(f'{call:08X} cmd={cmd} AFS={i} {name} intro={intro} loop={loop} bytes={out.tell()-pos}',flush=True)
            out.seek(0);out.write(head)
        temp.replace(output)
    print(output.name,output.stat().st_size)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--afs',type=Path,required=True)
    parser.add_argument('--dll',type=Path,default=HERE/'palbgm.dll')
    args=parser.parse_args()
    pack(args.afs,args.dll,PROJECT/'build/data/select_bgm.nau')
