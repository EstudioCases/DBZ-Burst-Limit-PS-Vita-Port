"""Write a minimal param.sfo for the separate PAL development build."""
import sys
import struct
from pathlib import Path
def make():
    strings={"APP_VER":("02.24",8),"CATEGORY":("gd",4),"STITLE":("Burst Limit Arena",52),
             "TITLE":("Burst Limit - Arena 224",128),
             "TITLE_ID":("BLVIT0224",12),"VERSION":("02.24",8),
             "PSP2_SYSTEM_VER":(0x03570000,4),"ATTRIBUTE":(0,4),"PARENTAL_LEVEL":(0,4)}
    table,keys,data=bytearray(),bytearray(),bytearray()
    for k,(v,cap) in sorted(strings.items()):
        text=isinstance(v,str)
        raw=v.encode('utf-8')+b'\0' if text else struct.pack('<I',v)
        assert len(raw)<=cap
        table+=struct.pack('<HHIII',len(keys),0x204 if text else 0x404,len(raw),cap,len(data))
        keys+=k.encode()+b'\0'
        data+=raw.ljust(cap,b'\0')
    keys+=bytes(-len(keys)%4)
    start=20+len(table)
    return struct.pack('<4sIIII',b'\0PSF',0x101,start,start+len(keys),len(strings))+table+keys+data
if __name__=='__main__':
    dest=Path(sys.argv[1])
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_bytes(make())
