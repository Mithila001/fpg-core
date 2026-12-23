"""Single trial worker, separate from NiceGUI and shared Lab jobs."""

import os
from copy import deepcopy
from dataclasses import asdict
from importlib import import_module
from threading import Event, Lock

from fpg_lab.foundation.activity import activity

from . import storage
from .config import MANIFEST_VERSION
from .runner import run

_lock = Lock()
_thread = None
_cancel = None
_active_path = None


@activity.work()
def start(request, profile, settings, provenance):
    global _thread, _cancel, _active_path
    with _lock:
        if _thread is not None and _thread.is_alive():
            raise RuntimeError("A T01A run is already active")
        # Plotly's optional pandas lookup can read sys.modules without waiting
        # for an import in another thread. Finish that import on the UI thread
        # before starting pyribs or navigating to the chart workspace.
        import_module("pandas")
        _cancel = Event()
        _active_path = storage.create()
        storage.snapshot(
            _active_path,
            {
                "version": MANIFEST_VERSION,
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
            },
        )
        _thread = activity.thread(
            target=run,
            args=(deepcopy(request), deepcopy(profile), settings),
            kwargs={"path": _active_path, "cancel": _cancel, "provenance": deepcopy(provenance)},
            name="t01a-worker",
        )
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
