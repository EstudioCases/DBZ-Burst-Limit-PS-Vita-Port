"""Inspect the eight PAL ultimate contact scripts. No simulation of branches."""
from pathlib import Path
import argparse
import re
from struct import unpack_from as u
from mesh import amb_records
from animation import MotionBank, read_actions
from dialogue import calls


ROOT=Path(__file__).resolve().parents[1]
# Decoded argument 3 of SPX 0x1a (ground case). Branches use an action
# base plus a local selector, e.g. 1374, 1374+1, 1374+2 in Bardock.
# Each (start,slot,route) is relative to that thread's own start.
SCHEDULE={
 ('TRX',1360): ([(0,1361,0)],[(0,1362,0)]),
 ('TRX',1300): ([(0,1301,0)],[(0,1302,0)]),
 ('18G',1360): ([(0,1361,0)],[(0,1362,0)]),
 ('16G',1300): ([(0,1301,0)],[(0,1302,0),(0,1303,1)]+[(f,1304,0) for f in (230,245,260,275)]),
 ('BDK',1360): ([(0,1361,0),(220,1362,0)],[(0,1374,0),(63,1375,0),(220,1376,0)]),
 ('CEL',1300): ([(0,1301,0),(0,1304,1)],[(0,1302,0),(0,1305,1)]),
 ('NAP',1300): ([(0,1301,0),(0,1303,1)],[(0,1302,0),(0,1304,1)]),
 ('SBM',1360): ([(0,1361,0),(0,1362,1)],[(0,1365,0),(0,1366,1)]),
}
FORK=re.compile(rb'\x01\x30(....)\x00\x91\x00',re.S)

def programs(sp,program):
    start,z,n=u('>III',sp,16)
    q=u('>'+str(n)+'I',sp,start)
    s=sp[z:]
    j=q[program]
    end=min([i for i in q if i>j]+[len(s)])
    offsets=[int.from_bytes(w[1],'little') for w in FORK.finditer(s,j,end)]
    if not offsets or any(x<j or x>=end for x in offsets):
        raise ValueError(f'Unsupported SPX script {program}')
    for num,w in enumerate(offsets):
        stop=min([x for x in offsets if x>w]+[end])
        fr=0
        for ip,op,v in calls(s,w,stop):
            if op==0 and v:
                fr+=v[0]
            if op in (0x205,0x53,0x93,0x1a):
                yield num,w,ip,fr,op,v
