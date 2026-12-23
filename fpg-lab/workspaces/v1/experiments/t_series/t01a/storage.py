"""T01A run snapshots, replay observations and process recovery."""

import os

from fpg_lab.foundation.execution import claim_file
from fpg_lab.foundation.json_storage import read_json, write_json
from infrastructure.storage import run_root
from fpg_lab.foundation.run_storage import (
    list_runs, metadata, new_run, now, observation_path, write_metadata, write_snapshot,
)

ROOT = run_root("t_series", "t01a")
CONFIG_KEYS = ("request", "profile", "settings", "provenance", "versions", "effective_core")


def create(root=None):
    return new_run(ROOT if root is None else root)


def snapshot(path, data, *, name="manifest"):
    if name != "manifest":
        write_json(path / f"{name}.zlib", data, durable=False)
        return
    summary = {key: data[key] for key in ("run_id", "status", "process_id", "evaluated", "stop_reason") if key in data}
    previous = metadata(path) if (path / "metadata.json").is_file() else {}
    summary["created_at"] = previous.get("created_at", now())
    config = {key: data[key] for key in CONFIG_KEYS if key in data}
    # Publish resolved Core settings once they are available.
    summary["configuration_keys"] = sorted(config)
    if summary["configuration_keys"] == previous.get("configuration_keys"):
        config = None
    write_snapshot(path, config, {k: v for k, v in data.items() if k not in CONFIG_KEYS}, summary)


def append(path, record, *, name="observations", index=None):
    if name == "history":
        target = path / "history" / f"{index}.zlib"
    else:
        target = observation_path(path, record["evaluation_id"])
    write_json(target, record, durable=False)


def read(path, *, name="manifest"):
    if name != "manifest":
        return read_json(path / f"{name}.zlib")
    result = read_json(path / "results.zlib")
    summary = metadata(path)
    result["status"] = summary["status"]
    if "stop_reason" in summary:
        result["stop_reason"] = summary["stop_reason"]
    return {**read_json(path / "configuration.json"), **result}


def has_observation(path, index):
    return observation_path(path, index).is_file()


def observation(path, index):
    return read_json(observation_path(path, index))


def observations(path):
    index = 1
    while (target := observation_path(path, index)).is_file():
        yield read_json(target)
        index += 1


def recover(path):
    """Mark a run interrupted when its recorded local process no longer exists."""
    data = metadata(path)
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
        write_metadata(path, data)
    return data


def runs(limit=None):
    summaries = []
    for folder, _ in list_runs(ROOT)[:limit]:
        try:
            summaries.append((folder, recover(folder)))
        except (OSError, ValueError, KeyError):
            continue
    return summaries


def claim():
    return claim_file(ROOT / ".active.lock", "Another T01A operation is active")
