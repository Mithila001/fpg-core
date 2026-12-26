"""Local named T03-A arrangements."""
from pathlib import Path
from threading import RLock

from fpg_lab.foundation.configuration import local_document, write_config
from fpg_lab.foundation.settings import workspace_local

PATH = workspace_local() / "t03a" / "setups.toml"
DEFAULT_SETUPS = Path(__file__).resolve().parent / "config" / "setups.toml"
LOCK = RLock()


def list_setups():
    with LOCK:
        return local_document(PATH, DEFAULT_SETUPS)


def save_setup(name, draft):
    name = name.strip()
    if not name or len(name) > 100:
        raise ValueError("Enter a setup name of up to 100 characters")
    with LOCK:
        setups = list_setups()
        setups[name] = draft
        write_config(PATH, setups)


def delete_setup(name):
    with LOCK:
        setups = list_setups()
        if name not in setups:
            raise ValueError("Setup no longer exists")
        del setups[name]
        write_config(PATH, setups)
