"""Trial-local manifests and independently compressed, seekable observations."""
import json
import os
import struct
import zlib
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import sleep
from uuid import uuid4

from fpg_lab.foundation.serialization import to_jsonable

from fpg_lab.foundation.settings import DATA_DIR

ROOT = DATA_DIR / "t02a"
VERSION = 2
OBSERVATIONS = "observations.bin"
MAX_TEMPORARY_BYTES = 128 * 1024 * 1024
_LENGTH = struct.Struct(">I")
_lock = Lock()


@dataclass
class _TemporaryRun:
    path: Path
    observations: BytesIO = field(default_factory=BytesIO)
    manifest: bytes | None = None


_temporary: _TemporaryRun | None = None


def _memory(path):
    return _temporary if _temporary is not None and _temporary.path == path else None


def create(root=None, *, save_results=True):
    """Create a saved run or replace the previous process-local temporary run."""
    global _temporary
    parent = Path(root) if root is not None else ROOT
    path = parent / uuid4().hex
    with _lock:
        if save_results:
            parent.mkdir(parents=True, exist_ok=True)
            path.mkdir()
        _temporary = None if save_results else _TemporaryRun(path)
    return path


def is_temporary(path):
    with _lock:
        return _memory(path) is not None


def _json_bytes(data):
    return json.dumps(to_jsonable(data), allow_nan=False, separators=(",", ":")).encode("utf-8")


def snapshot(path, data):
    payload = _json_bytes(data)
    with _lock:
        memory = _memory(path)
        if memory is not None:
            memory.manifest = payload
            return
    target = path / "manifest.json"
    temp = path / "manifest.tmp"
    temp.write_bytes(payload)
    for attempt in range(10):
        try:
            with _lock:
                os.replace(temp, target)
            return
        except PermissionError:
            if attempt == 9:
                raise
            sleep(.05)


def read(path):
    with _lock:
        memory = _memory(path)
        if memory is not None:
            payload = memory.manifest
            if payload is None:
                raise FileNotFoundError("Temporary run has no manifest yet")
        else:
            payload = (path / "manifest.json").read_bytes()
    data = json.loads(payload)
    if data.get("version") != VERSION:
        raise ValueError("Unsupported T02A result format; start a new run")
    return data


def append(path, record):
    # Each frame is independently decompressible. Its byte offset stays valid
    # while more frames are appended, in both the file and memory backends.
    payload = zlib.compress(_json_bytes(record), level=1)
    frame = _LENGTH.pack(len(payload)) + payload
    with _lock:
        memory = _memory(path)
        if memory is not None:
            stream = memory.observations
            offset = stream.seek(0, os.SEEK_END)
            if offset + len(frame) > MAX_TEMPORARY_BYTES:
                raise MemoryError("Temporary result limit (128 MiB) reached; enable Save results or reduce the evaluation budget")
            stream.write(frame)
            return offset
        with (path / OBSERVATIONS).open("ab") as stream:
            offset = stream.tell()
            stream.write(frame)
            return offset


def _read_frame(stream, offset):
    stream.seek(offset)
    header = stream.read(_LENGTH.size)
    if len(header) != _LENGTH.size:
        raise ValueError("Missing observation header")
    size = _LENGTH.unpack(header)[0]
    payload = stream.read(size)
    if len(payload) != size:
        raise ValueError("Incomplete observation record")
    try:
        return json.loads(zlib.decompress(payload))
    except zlib.error as exc:
        raise ValueError("Invalid compressed observation") from exc


def observation(path, offset):
    with _lock:
        memory = _memory(path)
        if memory is not None:
            return _read_frame(memory.observations, offset)
        with (path / OBSERVATIONS).open("rb") as stream:
            return _read_frame(stream, offset)


def runs():
    with _lock:
        temporary_path = _temporary.path if _temporary is not None else None
    paths = list(ROOT.iterdir()) if ROOT.exists() else []
    if temporary_path is not None and temporary_path not in paths:
        paths.append(temporary_path)
    records = []
    for path in paths:
        try:
            if path == temporary_path or path.is_dir():
                records.append((path, read(path)))
        except (OSError, ValueError):
            continue
    return sorted(records, key=lambda item: item[1].get("created_at", ""), reverse=True)


def passing_index(path, data, *, start=0):
    """Read only committed observations if an index is absent."""
    if "passing_candidates" in data:
        return data["passing_candidates"][start:]
    result = []
    for offset in data.get("offsets", [])[start:]:
        r = observation(path, offset)
        if r["scores"]["passed"]:
            result.append({"evaluation_id": r["evaluation_id"], "score": r["scores"]["score"],
                           "passed": True, "cell": r["cell"], "offset": offset})
    return result
