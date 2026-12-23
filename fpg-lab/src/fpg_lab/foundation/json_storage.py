"""Read and atomically replace Lab JSON documents and compressed run records."""

import json
import os
import zlib
from pathlib import Path
from tempfile import NamedTemporaryFile

from .serialization import to_jsonable

def read_json(path):
    if path.suffix == ".zlib":
        return json.loads(zlib.decompress(path.read_bytes()))
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent,
                                suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            payload = json.dumps(to_jsonable(value), indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
            handle.write(zlib.compress(payload, level=1) if path.suffix == ".zlib" else payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
