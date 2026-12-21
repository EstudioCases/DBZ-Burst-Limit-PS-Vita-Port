"""Recover the 138 damage thresholds of the original ultimate presentations."""
from pathlib import Path
import argparse
import struct
from cpk import Cpk
from mesh import amb_records

from pack_nat_audio import fighters

ROOT=Path(__file__).resolve().parents[1]
# This disc starts each ultimate presentation with a direct script call.
# The director block then calls three procedures. The second contains
# COMMON 125 and the shout of role 1, both with delay 0.
SE125_VOX138=bytes.fromhex(
    '08107d0810000120a2000280021210080b'
    '08100108208a000810000120a00002800212100c0b')


def script(sp,program):
    table,start,count=struct.unpack_from('>III',sp,16)
    if program>=count:
        raise ValueError(program)
    pc,=struct.unpack_from('>I',sp,table+program*4)
    code=sp[start:]
    def call(i):
        if code[i:i+2]==b'\x01\x30' and code[i+6:i+9]==b'\x02\x73\x02':
            return int.from_bytes(code[i+2:i+6],'little')
        return -1
    base=call(pc)
    if base<0 or code[pc+9:pc+10]!=b'\x76':
        return None
    procs=[call(base+0xa4+9*j) for j in range(3)]
    if not base<procs[0]<procs[1]<procs[2]<len(code):
        return None
    cue=procs[1]+20
    if not code.startswith(SE125_VOX138,cue):
        return None
    return cue+17
