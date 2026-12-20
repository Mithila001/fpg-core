"""Local named T03-A arrangements."""
from pathlib import Path
from threading import RLock

from fpg_lab.m_series.ma2.storage import read_json, write_json

PATH = Path(__file__).resolve().parent / "data" / "setups.json"
LOCK = RLock()


def list_setups():
    with LOCK:
        return read_json(PATH) if PATH.exists() else {}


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
