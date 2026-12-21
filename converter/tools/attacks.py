"""Read the attack profiles referenced by PAL collision events selected for the arena."""
import argparse
import csv
from pathlib import Path
import struct
from animation import read_actions
from cpk import Cpk
from mesh import amb_records
from pack_fighters import ACTORS, LOCAL, HOLD

MOVES = ('punch', 'kick', 'follow', 'shoot', 'super')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def windows(action):
    active = {}
    for e in action.events(1):
        if e.mode:
            require(e.slot not in active, f'Overlapping keys for {action.slot}/{e.slot}')
            active[e.slot] = e
        else:
            start = active.pop(e.slot)
            require(start.frame < e.frame, f'Invalid interval for {action.slot}/{e.slot}')
            flags = start.words[1] >> 16
            # 821B5484..54AC sets the low bit for these entries, including
            # raw flags 0x10. The normal strike path at 821869CC tests bit 0.
            if not (flags & 0x8000) and flags & 0xF1:
                flags |= 1
            if flags & 1:
                yield start, e.frame
    require(not active, f'Unclosed collision key for {action.slot}')
