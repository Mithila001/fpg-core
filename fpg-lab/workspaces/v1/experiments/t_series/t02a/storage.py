"""T02A file-backed and temporary replay storage."""

from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fpg_lab.foundation.json_storage import decode_json, encode_json, read_json, write_bytes
from infrastructure.storage import run_root
from fpg_lab.foundation.run_storage import (
    list_runs, metadata, new_run, observation_path, write_snapshot,
)

ROOT = run_root("t_series", "t02a")
VERSION = 3
MAX_TEMPORARY_BYTES = 128 * 1024 * 1024
CONFIG_KEYS = ("request", "configuration", "settings", "provenance", "effective_core")
_lock = Lock()


@dataclass
class _TemporaryRun:
    path: Path
    observations: dict[int, bytes] = field(default_factory=dict)
    observation_bytes: int = 0
    manifest: bytes | None = None


_temporary: _TemporaryRun | None = None


def _memory(path):
    return _temporary if _temporary is not None and _temporary.path == path else None


def create(root=None, *, save_results=True):
    """Create a saved run or replace the previous process-local temporary run."""
    global _temporary
    parent = Path(root) if root is not None else ROOT
    with _lock:
        path = new_run(parent) if save_results else parent / uuid4().hex
        _temporary = None if save_results else _TemporaryRun(path)
    return path


def is_temporary(path):
    with _lock:
        return _memory(path) is not None


def snapshot(path, data):
    with _lock:
        memory = _memory(path)
        if memory is not None:
            memory.manifest = encode_json(data, compressed=True)
            return
        summary = {key: data[key] for key in (
            "run_id", "created_at", "status", "evaluated", "passing_cells", "best_score", "save_results",
        ) if key in data}
        configuration = {key: data[key] for key in CONFIG_KEYS if key in data}
        previous = metadata(path) if (path / "metadata.json").is_file() else {}
        summary["configuration_keys"] = sorted(configuration)
        if summary["configuration_keys"] == previous.get("configuration_keys"):
            configuration = None
        result = {key: value for key, value in data.items() if key not in CONFIG_KEYS}
        write_snapshot(path, configuration, result, summary)


def read(path):
    with _lock:
        memory = _memory(path)
        if memory is not None:
            if memory.manifest is None:
                raise FileNotFoundError("Temporary run has no manifest yet")
            data = decode_json(memory.manifest, compressed=True)
        else:
            data = {**read_json(path / "configuration.json"), **read_json(path / "results.zlib")}
    if data.get("version") != VERSION:
        raise ValueError("Unsupported T02A result format; start a new run")
    return data


def append(path, record):
    index = record["evaluation_id"]
    target = observation_path(path, index)
    payload = encode_json(record, compressed=True)
    with _lock:
        memory = _memory(path)
        if memory is not None:
            old_size = len(memory.observations.get(index, b""))
            size = memory.observation_bytes - old_size + len(payload)
            if size > MAX_TEMPORARY_BYTES:
                raise MemoryError("Temporary result limit (128 MiB) reached; enable Save results or reduce the evaluation budget")
            memory.observations[index] = payload
            memory.observation_bytes = size
        else:
            write_bytes(target, payload, durable=False)
    return index


def observation(path, index):
    with _lock:
        memory = _memory(path)
        if memory is not None:
            if index not in memory.observations:
                raise FileNotFoundError(f"Observation {index} was not found")
            return decode_json(memory.observations[index], compressed=True)
        return read_json(observation_path(path, index))


def runs():
    records = list_runs(ROOT)
    with _lock:
        memory = _temporary
        if memory is not None and memory.manifest is not None:
            records.append((memory.path, decode_json(memory.manifest, compressed=True)))
    return sorted(records, key=lambda item: item[1].get("created_at", ""), reverse=True)
