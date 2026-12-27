"""Convert the PAL BR command and its two special motion slots to UAM1.
Ground/air contact frames are distinct. Share identical skeletal samples.
"""
from pathlib import Path
import argparse
from dataclasses import replace
from types import SimpleNamespace
from links227 import source, write_bank

RUSH=(1290,1802)

def model_input(cp,actor):
    raw=cp.read(f'PAC/CMN/CH/{actor}/{actor}M0.AMB')
    from air227 import layers, overlay, secondary
    inp=source(cp,actor,{RUSH[0]:RUSH[1]})
    bsk,actions,bank,hands,moves,aliases,extra,_=inp
    layer=layers(raw,actor)
    # Secondary motions can distinguish the air clip even when both
    # BSK entries refer to the same primary clip. Deduplicate per pair.
    mapping={};clips={};prepared={}
    for s in moves:
        act=actions[s]
        pair=act.motion,secondary(act)
        if pair not in mapping:
            key=mapping[pair]=len(mapping)
            clips[key]=overlay(bank.clip(act.motion),layer(pair[1]))
        prepared[s]=replace(act,motion=mapping[pair])
    return (*inp[:-1],(SimpleNamespace(clip=clips.__getitem__),prepared))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    write_bank(parser.parse_args().archive, 'rush227.amv', model_input, rush=True)
