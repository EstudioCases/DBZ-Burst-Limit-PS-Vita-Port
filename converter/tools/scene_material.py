"""Rebuild the character material keyframes in PAL story order."""
import argparse, csv, hashlib, json, math, sys
from pathlib import Path
from struct import unpack_from as u

ROOT=Path(__file__).resolve().parents[1]
FIELDS={0x217:'rim',0x1f4:'sun',0x1f5:'shade',0x200:'wave',0x210:'fade',0x216:'tint'}

def read_keys(v,scene,fields=FIELDS,reject_reset=True):
    from dialogue import calls, END, GUARD
    wait=u('<I',v,42)[0]-102
    live=False
    def track():
        nonlocal live
        for offset,op,args in calls(v,36,wait+36):
            if op==wait+0x2d4:live=True
            elif op==wait+0x2de:live=False
            elif live:
                if op>wait+0x600 and len(args)==7:
                    lo=op+36
                    hi=v.index(END,lo)
                    checks=[(g.end(),u('<I',g[3])[0]+36,g[1][0],g[2][0])
                            for g in GUARD.finditer(v,lo,hi)]
                    for b,sub,z in calls(v,lo,hi,args):
                        gates=[(slot,val) for left,right,slot,val in checks if left<=b<right]
                        if any(0x44<=s<=0x5c and args[(0x5c-s)//4]!=x for s,x in gates):continue
                        if sub in fields and any(not 0x44<=s<=0x5c for s,x in gates):
                            raise ValueError(('dynamic material',b))
                        yield b,sub,z
                else:yield offset,op,args
    t=0
    lights=[]
    events=[]
    reset=False
    for p,op,a in track():
        if op==wait and a:t+=a[0]
        if op==0x1f1:lights.append((p,t))
        if op in (0x214,0x1e0):reset=True
        if op in fields:events.append((t,p,op,a))
    expected=[(k['offset'],k['at']) for s in scene['shots'] for k in s['commands'] if k['op']==0x1f1]
    if t!=scene['ticks'] or expected!=lights or (reject_reset and reset and events):
        raise ValueError(('SPX clock, lights or reset',scene['episode'],t))
    return events
