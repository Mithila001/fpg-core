"""Atomic file replacement and JSON/Zlib serialization."""

import json
import os
import zlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep

from .serialization import to_jsonable


def encode_json(value, *, compressed=False):
    payload = json.dumps(to_jsonable(value), ensure_ascii=False, allow_nan=False,
                         separators=(",", ":") if compressed else None,
                         indent=None if compressed else 2).encode("utf-8")
    return zlib.compress(payload, level=1) if compressed else payload + b"\n"


def decode_json(payload, *, compressed=False):
    try:
        return json.loads(zlib.decompress(payload) if compressed else payload)
    except zlib.error as exc:
        raise ValueError("Invalid compressed JSON") from exc


def read_json(path):
    return decode_json(path.read_bytes(), compressed=path.suffix == ".zlib")


def write_bytes(path, payload, *, durable=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent, suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            handle.write(payload)
            if durable:
                handle.flush()
                os.fsync(handle.fileno())
        for attempt in range(10):
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                sleep(0.05)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def write_json(path, value, *, durable=True):
    write_bytes(path, encode_json(value, compressed=path.suffix == ".zlib"), durable=durable)
