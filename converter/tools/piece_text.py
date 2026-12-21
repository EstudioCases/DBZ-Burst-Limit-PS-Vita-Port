"""Pack PAL NFX + SPX cues in the same codepage as the resident Z Chronicle font."""
import argparse,csv,json
from pathlib import Path
from ui import Cpk,OutlinedFont
LANGS=('SP','UK','DU','FR','IT')
