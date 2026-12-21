"""SPX 105 in the 108 cinematics, actor banks 0/1/4/5. Include from blast_graph.py."""
import struct,hashlib
import numpy as np
from mesh import read_nux
from pack_aura import ACTORS, child, nodes, BLEND, particle, literal, node_tail, surfaces

# owner (resolved from local cast slot), selector, AME. KLL 1/41 has no #AME.
# GOK 1/40..41 and RAD 1/40 are already bound to the cannon203 queue.
GROUPS={'BDK':{1:[41],5:[23]},'BRL':{5:[23]},'CEL':{1:[40]},
        'FRZ':{0:[18],1:[40,41,42,44,45,46,47,48,49],4:[42]},
        'GHM':{1:[40,41]},'GHS':{5:[23]},'GOK':{1:[42,43,44,45,46,47,50],4:[18,42]},
        'PIC':{4:[40]},'SBM':{1:[40,41,42]},'VGT':{1:[40,41],4:[41]}}

def vec(v):return ','.join(literal(float(x)) for x in v)
