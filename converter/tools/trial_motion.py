"""Convert MOVIE.AFS menu loops to 960x544 RGB sparse video. No H264 intermediates."""
from pathlib import Path
import sys, argparse, ctypes as C, subprocess as sp, struct, tempfile, shutil, os, hashlib
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
# AFS index, count, peak allowed per-component error (0..255), RGB step
MODE=((8,450,5,4),(9,780,5,4),(7,450,5,4))
PIX=960*544
MAX_BYTES=256*1024*1024
HEADER=16384


def compiler(directory):
    return Path(__file__).with_name('trial_pack.dll')


def frames(afs,num):
    """The EU MPEG program stream has no audio. The boundary comes from AFS."""
    with afs.open('rb') as f:
        assert f.read(8)==b'AFS\0\x10\0\0\0'
        f.seek(8+num*8)
        start,size=struct.unpack('<II',f.read(8))
        assert start>=136 and start+size<=afs.stat().st_size
    with tempfile.TemporaryDirectory() as td:
        sfd=Path(td)/'movie.sfd'
        with afs.open('rb') as f,sfd.open('xb') as t:
            f.seek(start)
            while size:
                block=f.read(min(size,1<<20))
                if not block:raise EOFError(afs)
                size-=len(block)
                t.write(block)
        args=['ffmpeg','-nostdin','-loglevel','error','-threads','2','-i',str(sfd),
              '-an','-filter_threads','1','-vf','scale=960:544:flags=bicubic',
              '-pix_fmt','rgba','-f','rawvideo','-fps_mode','passthrough','-threads','1','pipe:1']
        with sp.Popen(args,stdout=sp.PIPE) as p:
            while True:
                block=p.stdout.read(4*PIX)
                if not block:break
                assert len(block)==4*PIX
                yield block
            if p.wait()!=0:raise ValueError(num)


def build(afs,out,dll):
    lib=C.CDLL(str(dll.resolve()))
    lib.tr_encode.argtypes=[C.c_char_p,C.c_void_p,C.c_int,C.c_int,C.c_uint]
    lib.tr_pixels.restype=C.POINTER(C.c_uint8)
    dst=C.create_string_buffer(5*PIX)
    dec=np.ctypeslib.as_array(lib.tr_pixels(),shape=(4*PIX,))
    out.write(bytes(HEADER))
    header=bytearray(HEADER)
    pos=16
    for index,count,threshold,step in MODE:
        peaks=[]; sqsum=0; starts=[]; crc=hashlib.sha256()
        lut=C.create_string_buffer(1024)
        lib.tr_init(step)
        # Fit each codebook to the actual differences throughout this movie.
        for i,pic in enumerate(frames(afs,index)):
            lib.tr_encode(pic,dst,i==0,1,threshold)
        lib.tr_table(step,lut)
        for t,frame in enumerate(frames(afs,index)):
            starts.append(out.tell())
            n=lib.tr_encode(frame,dst,t==0,0,threshold)
            out.write(memoryview(dst)[:n])
            crc.update(dec)
            delta=dec.astype(np.int16)-np.frombuffer(frame,dtype='u1')
            peaks.append(int(np.abs(delta).max()))
            sqsum+=int(np.sum(delta*delta,dtype=np.int64))
        assert len(starts)==count,(len(starts),count)
        starts.append(out.tell())
        assert max(peaks)<=threshold
        print('AFS %d: %d frames, %d bytes, largest P-frame %d; RGB max %d PSNR %.2f dB; SHA256 %s'%(
            index,count,starts[-1]-starts[0],max(np.diff(starts)[1:]),max(peaks),
            10*np.log10(3*PIX*len(peaks)*255.**2/sqsum),crc.hexdigest()),flush=True)
        phrase=struct.pack('<4I',index,count,threshold,step)+lut.raw+struct.pack('<%dI'%len(starts),*starts)
        header[pos:pos+len(phrase)]=phrase
        pos+=len(phrase)
    total=out.tell()
    print('TM01 byte count',total,flush=True)
    if pos>HEADER or total>MAX_BYTES:raise ValueError((pos,total))
    struct.pack_into('<4s3I',header,0,b'TM01',total,960,544)
    out.seek(0)
    out.write(header)
    out.seek(0)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('afs',type=Path)
    parser.add_argument('--out',type=Path,default=ROOT/'build/data/motion197.pal')
    parser.add_argument('--dll',type=Path)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as td,tempfile.TemporaryFile() as output:
        if args.dll is None:
            # Load the temporary DLL in a child so it can be unlinked on Windows.
            dll=compiler(td)
            sp.run([sys.executable,'-B',__file__,*sys.argv[1:],'--dll',str(dll)],check=True)
            return
        build(args.afs,output,args.dll)
        with args.out.open('rb' if args.check else 'xb') as f:
            if args.check:
                while True:
                    a,b=output.read(1<<20),f.read(1<<20)
                    if a!=b:raise ValueError('Bank differs')
                    if not a:break
                print('motion197 verified')
            else:shutil.copyfileobj(output,f,1<<20)


if __name__=='__main__':main()
