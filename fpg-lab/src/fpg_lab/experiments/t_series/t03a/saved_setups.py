"""Local named T03-A arrangements."""
from pathlib import Path
from threading import RLock

from fpg_lab.foundation.json_storage import read_json, write_json
from fpg_lab.foundation.settings import LOCAL_CONFIG

PATH = LOCAL_CONFIG / "t03a" / "setups.json"
DEFAULT_SETUPS = Path(__file__).resolve().parent / "config" / "setups.json"
LOCK = RLock()


def list_setups():
    with LOCK:
        return read_json(PATH if PATH.exists() else DEFAULT_SETUPS)


def save_setup(name, draft):
    name = name.strip()
    if not name or len(name) > 100:
        raise ValueError("Enter a setup name of up to 100 characters")
    with LOCK:
        setups = list_setups()
        setups[name] = draft
        write_json(PATH, setups)


def delete_setup(name):
    with LOCK:
        setups = list_setups()
        if name not in setups:
            raise ValueError("Setup no longer exists")
        del setups[name]
        write_json(PATH, setups)
