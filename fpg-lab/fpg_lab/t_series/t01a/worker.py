"""Single trial worker, separate from NiceGUI and shared Lab jobs."""

import os
from copy import deepcopy
from dataclasses import asdict
from math import isfinite
from threading import Event, Lock, Thread

from . import storage
from .runner import run

_lock = Lock()
_thread = None
_cancel = None
_active_path = None


def start(request, profile, settings, provenance):
    global _thread, _cancel, _active_path
    with _lock:
        if _thread is not None and _thread.is_alive():
            raise RuntimeError("A T01A run is already active")
        _cancel = Event()
        _active_path = storage.create()
        storage.snapshot(
            _active_path,
            {
                "version": 1,
                "run_id": _active_path.name,
                "status": "running",
                "process_id": os.getpid(),
                "request": request,
                "profile": profile,
                "settings": asdict(settings),
                "provenance": provenance,
                "evaluated": 0,
                "usable": 0,
                "rejected": 0,
                "failed": 0,
                "skipped": 0,
                "elites": [],
                "history": [],
                "solver": [],
            },
        )
        _thread = Thread(
            target=run,
            args=(deepcopy(request), deepcopy(profile), settings),
            kwargs={"path": _active_path, "cancel": _cancel, "provenance": deepcopy(provenance)},
            name="t01a-worker",
            daemon=False,
        )
        _thread.start()
        return _active_path


def cancel(path):
    with _lock:
        if _active_path == path and _thread is not None and _thread.is_alive():
            _cancel.set()
            return True
        return False


def shutdown():
    with _lock:
        thread = _thread
        if thread is not None and thread.is_alive():
            _cancel.set()
    if thread is not None:
        thread.join()


def start_solve(path, evaluation_id, seconds):
    """Run one explicit solve without racing a search or another solve."""
    global _thread, _cancel, _active_path
    from .solver import solve

    with _lock:
        if _thread is not None and _thread.is_alive():
            raise RuntimeError("A T01A operation is already active")
        manifest = storage.read(path)
        elite = next(
            (e for e in manifest.get("elites", []) if e["evaluation_id"] == evaluation_id), None
        )
        if elite is None:
            raise ValueError("Select a current elite")
        if not isfinite(seconds) or seconds <= 0:
            raise ValueError("Solver seconds must be positive")
        _active_path = path
        _cancel = Event()

        claim = storage.claim()
        claim.__enter__()

        def execute():
            try:
                result = solve(manifest, elite, seconds)
                manifest.setdefault("solver", []).append(result)
                storage.snapshot(path, manifest)
            finally:
                claim.__exit__(None, None, None)

        _thread = Thread(target=execute, name="t01a-solver", daemon=False)
        try:
            _thread.start()
        except Exception:
            claim.__exit__(None, None, None)
            raise
