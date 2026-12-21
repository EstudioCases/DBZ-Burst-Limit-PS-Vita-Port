"""Link PAL #BSK track 7, subtype 4, to BSP_*.AMB #AST projectile profiles."""
import argparse
import csv
import math
from pathlib import Path
import struct
from cpk import Cpk
from mesh import amb_records
from pack_fighters import ACTORS

ROOT = Path(__file__).resolve().parents[1]
FIELDS = (0x10,0x12,0x14,0x16,0xdc,0xde,0xc8,0xca,0xec)
KINDS = {0:'beam',1:'projectile',2:'field',3:'disc',7:'held_orb',8:'spread',
         9:'controlled',12:'piercing',13:'swarm',16:'salvo',18:'special'}


def check(test, why):
    if not test:
        raise ValueError(why)


def profiles(cpk, actor):
    group = cpk.read(f'PAC/CMN/CH/{actor}/BSP_{actor[2:]}.AMB')
    ast = next(iter(amb_records(next(iter(amb_records(group)))[2])))[2]
    n, start = struct.unpack_from('>2I',ast,12)
    check(ast[:4]==b'#AST' and len(ast)==start+336*n, actor)
    out = []
    for i in range(n):
        pos = start+i*336
        base = tuple(struct.unpack_from('>h',ast,pos+offset)[0] for offset in FIELDS)
        origin = struct.unpack_from('>I',ast,pos+0x2c)[0]
        params = tuple(struct.unpack_from('>f',ast,pos+offset)[0] for offset in (0x1c,0x24,0x28,0xcc,0xd0))
        out.append((base,(origin,*params)))
    return out
