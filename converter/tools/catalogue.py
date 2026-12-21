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
