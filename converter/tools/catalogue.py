"""Small, versioned conversion tables indexed by scene or disc slot."""
import json
from functools import lru_cache
from pathlib import Path
INDEX=Path(__file__).resolve().parents[1]/'index'
@lru_cache(maxsize=None)
def lookup(name):
    if not name.replace('_','').isalnum():
        raise ValueError('Invalid table')
    return json.loads((INDEX/(name+'.json')).read_bytes())


def bank_path(build, logical):
    # Animation writers retain stable access to build/data/*.bvg (BVG3/4).
    # All final BVG5 files live separately until copied into the Vita layout.
    return build / "bvg5" / Path(logical).name if logical.endswith(".bvg") else build / logical
