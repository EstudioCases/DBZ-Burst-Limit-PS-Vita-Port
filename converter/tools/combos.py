"""Export PAL normal-state physical command trees from M0 #BCM, #BSK and #AMM."""
import argparse
import csv
import math
from pathlib import Path
import struct
from animation import MotionBank, read_actions
from attacks import windows
from cpk import Cpk
from mesh import amb_records
from pack_fighters import ACTORS, BODY_RECORD


ROOT = Path(__file__).resolve().parents[1]
NODE = struct.Struct('>4H2I8H8I')
