"""Private, atomic connection storage; legacy BofA files remain untouched."""
import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state'

@contextmanager
def locked(name):
    STATE.mkdir(exist_ok=True)
    with open(STATE / name, 'a') as lock:
        os.chmod(lock.name, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield

def read_json(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default

def items():
    saved = read_json(STATE / 'plaid_items.json', [])
    legacy = read_json(STATE / 'plaid_item.json')
    if legacy and not any(i['item_id'] == legacy['item_id'] for i in saved):
        saved = [legacy, *saved]
    return saved

def save_item(item):
    with locked('connections.lock'):
        saved = items()
        saved = [i for i in saved if i['item_id'] != item['item_id']]
        saved.append(item)
        fd, name = tempfile.mkstemp(dir=STATE, prefix='.items-')
        try:
            with os.fdopen(fd, 'w') as f:
                json.dump(saved, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, STATE / 'plaid_items.json')
        finally:
            if os.path.exists(name):
                os.unlink(name)

def institution_name(item):
    return (item.get('institution') or {}).get('name') or 'Connected institution'
