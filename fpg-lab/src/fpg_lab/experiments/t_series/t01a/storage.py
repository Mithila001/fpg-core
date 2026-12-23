"""Run-local JSON snapshots and append-only observations."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from time import sleep
from uuid import uuid4

from fpg_lab.foundation.serialization import to_jsonable

from fpg_lab.foundation.settings import DATA_DIR

ROOT = DATA_DIR / "t01a"
_snapshot_lock = Lock()


def create(root=None):
    parent = Path(root or ROOT)
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / uuid4().hex
    path.mkdir(parents=True, exist_ok=False)
    return path


def snapshot(path, data, *, name="manifest"):
    target = path / f"{name}.json"
    temporary = path / f"{name}.tmp"
    temporary.write_text(json.dumps(to_jsonable(data), indent=2, allow_nan=False), encoding="utf-8")
    # Windows readers outside this process can briefly block atomic replacement.
    for attempt in range(10):
        try:
            with _snapshot_lock:
                os.replace(temporary, target)
            break
        except PermissionError:
            if attempt == 9:
                raise
            sleep(0.05)


def append(path, record, *, name="observations"):
    with (path / f"{name}.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(to_jsonable(record), allow_nan=False) + "\n")
        stream.flush()


def read(path, *, name="manifest"):
    with _snapshot_lock:
        return json.loads((Path(path) / f"{name}.json").read_text(encoding="utf-8"))


def observations(path):
    file = Path(path) / "observations.jsonl"
    if file.exists():
        with file.open(encoding="utf-8") as stream:
            yield from (json.loads(line) for line in stream if line.strip())


def recover(path):
    """Mark a run interrupted when its recorded local process no longer exists."""
    data = read(path)
    pid = data.get("process_id")
    if data.get("status") not in ("running", "solving") or not isinstance(pid, int):
        return data
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x1000, False, pid)
        if handle:
            code = wintypes.DWORD()
            kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            valid = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
            kernel.CloseHandle(handle)
            alive = not valid or code.value == 259
        else:
            alive = ctypes.get_last_error() != 87  # unknown/inaccessible is not proof of death
    else:
        try:
            os.kill(pid, 0)
            alive = True
        except ProcessLookupError:
            alive = False
        except PermissionError:
            alive = True
    if not alive:
        data["status"] = "interrupted"
        data["stop_reason"] = "process_exit"
        snapshot(path, data)
    return data


def runs(limit=None):
    """Return run summaries, recovering interrupted runs before returning them."""
    if not ROOT.exists():
        return []
    folders = sorted(ROOT.iterdir(), key=lambda path: path.stat().st_mtime, reverse=True)
    summaries = []
    for folder in folders[:limit]:
        if not (folder / "manifest.json").is_file():
            continue
        try:
            summaries.append((folder, recover(folder)))
        except (OSError, ValueError, KeyError):
            continue
    return summaries


@contextmanager
def claim():
    """Allow one trial operation across the UI and headless processes."""
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / ".active.lock").open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another T01A operation is active") from exc
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
