"""Read the PAL NTXR v1 texture arrays in NUT and NUX. Keep the full mip chain."""
from dataclasses import dataclass
import struct
from array import array


def _level(fmt, w, h, span, reduced):
    """Return stored dimensions and bytes, excluding NTXR alignment."""
    if fmt in (19, 20):
        length = w*h*4
    else:
        block = 8 if fmt == 0 else 16
        length = ((w+3)//4)*((h+3)//4)*block
        if reduced and fmt == 1 and span < length:
            # PAL UICMN_16G, GOK, KLL and TSH have non-power-of-two
            # DXT3 chains. Their table counts complete BC2 blocks only,
            # down to a single block. Do not invent missing edge pixels.
            if w >= 4: w &= ~3
            if h >= 4: h &= ~3
            length = max(1,w//4)*max(1,h//4)*block
    if span not in (length, (length+15)&~15):
        raise ValueError(f'Bad mip size {span}, expected {length} bytes at {w}x{h}')
    return w,h,length


@dataclass(frozen=True)
class Surface:
    gid: int
    width: int
    height: int
    fmt: int
    mips: tuple[bytes,...]

    def level_size(self,level=0):
        """Dimensions actually encoded in this level of the PAL atlas."""
        w,h=max(1,self.width>>level),max(1,self.height>>level)
        return _level(self.fmt,w,h,len(self.mips[level]),level>0)[:2]

    def pixels(self,level=0):
        """Unpack the specified level as RGBA8 for linear Vita uploads or tests."""
        from PIL import Image
        w,h=self.level_size(level)
        # All twenty PAL format-20 UICMN_TAB surfaces store opaque FF,R,G,B.
        if self.fmt in (19,20):
            return Image.frombytes('RGBA',(w,h),self.mips[level],'raw','ARGB')
        return Image.frombytes('RGBA',(w,h),self.mips[level],'bcn',(self.fmt+1,('DXT1','DXT3','DXT5')[self.fmt]))

def surfaces(data):
    off=0
    while True:
        off=data.find(b'NTXR',off)
        if off<0:break
        ver,count=struct.unpack_from('>HH',data,off+4)
        if ver!=0x100 or count>4096:raise ValueError((ver,count))
        off+=16
        for _ in range(count):
            size,n,hdr,levels,fmt,w,h=struct.unpack_from('>I4xIH3xBHHH',data,off)
            start=off+hdr
            if not (hdr>=0x20 and n+hdr<=size and off+size<=len(data) and 0<w<=4096 and 0<h<=4096):
                raise ValueError(f'Invalid texture header at {off:#x}')
            tag=data.find(b'GIDX',off,start)
            if tag<0 or tag+16>start:raise ValueError('Missing GIDX')
            gid=struct.unpack_from('>I',data,tag+8)[0]
            if fmt not in (0,1,2,19,20):raise ValueError(f'format {fmt} at {off:#x}')
            # The multi-level header contains big-endian byte extents
            # before eXt/GIDX. In particular a final 8-byte DXT1 block
            # can occupy 16 bytes. Skip padding before the next level.
            if levels>1:
                if off+0x30+4*levels>tag-16:
                    raise ValueError(f'Truncated mip table at {off:#x}')
                spans=struct.unpack_from(f'>{levels}I',data,off+0x30)
                if sum(spans)!=n:raise ValueError(f'Bad mip table at {off:#x}')
            else:
                spans=(n,)
            imgs=[]
            pos=start
            for i,span in enumerate(spans):
                x,y=max(1,w>>i),max(1,h>>i)
                _,_,length=_level(fmt,x,y,span,i>0)
                raw=data[pos:pos+length]
                if fmt==20 and raw[::4]!=b'\xff'*(length//4):
                    raise ValueError(f'Unexpected PAL format-20 channel at {pos:#x}')
                if fmt not in (19,20):
                    pairs=array('H',raw)
                    pairs.byteswap()
                    raw=pairs.tobytes()
                imgs.append(raw)
                pos+=span
            yield Surface(gid,w,h,fmt,tuple(imgs))
            off+=size
