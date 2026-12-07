"""Independent file-backed run manifests and seekable candidate replay."""
import json
import os
from pathlib import Path
from threading import Lock
from time import sleep
from uuid import uuid4

from fpg_lab.core.serialization import to_jsonable

ROOT = Path(__file__).resolve().parent / "results"
_lock = Lock()


def create(root=None):
    parent = Path(root) if root is not None else ROOT
    parent.mkdir(parents=True,exist_ok=True)
    path = parent / uuid4().hex
    path.mkdir()
    return path


def snapshot(path, data):
    target = path/"manifest.json"
    temp = path/"manifest.tmp"
    temp.write_text(json.dumps(to_jsonable(data),allow_nan=False),encoding="utf-8")
    for attempt in range(10):
        try:
            with _lock:
                os.replace(temp,target)
            return
        except PermissionError:
            if attempt==9:
                raise
            sleep(.05)


def read(path):
    with _lock:
        return json.loads((path/"manifest.json").read_text(encoding="utf-8"))


def append(path, record):
    payload = (json.dumps(to_jsonable(record),allow_nan=False)+"\n").encode("utf-8")
    with (path/"observations.jsonl").open("ab") as stream:
        offset = stream.tell()
        stream.write(payload)
    return offset


def observation(path, offset):
    with (path/"observations.jsonl").open("rb") as stream:
        stream.seek(offset)
        return json.loads(stream.readline())


def runs():
    if not ROOT.exists():
        return []
    records = []
    for path in ROOT.iterdir():
        try:
            if path.is_dir():
                data = read(path)
                records.append((path,data))
        except (OSError,ValueError):
            continue
    return sorted(records,key=lambda item:item[1].get("created_at",""),reverse=True)
