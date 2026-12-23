"""Run worker owned exclusively by T02A; cooperative cancellation."""
from copy import deepcopy
from importlib import import_module
from threading import Event, Lock

from fpg_lab.foundation.activity import activity

from . import storage

_lock = Lock()
_thread = None
_cancel = None
_path = None


@activity.work()
def start(request, config, settings, provenance=None, *, save_results=True):
    global _thread,_cancel,_path
    from .runner import run,new_manifest
    with _lock:
        if _thread is not None and _thread.is_alive():
            raise RuntimeError("A T02A search is already running")
        # Finish pandas import before the worker starts, avoiding Plotly's
        # optional pandas discovery racing with pyribs' import.
        import_module("pandas")
        request,config = deepcopy(request),deepcopy(config)
        _cancel = Event()
        _path = storage.create(save_results=save_results)
        manifest = new_manifest(_path,request,config,settings,provenance)
        storage.snapshot(_path,manifest)
        _thread = activity.thread(target=run,args=(request,config,settings),
                         kwargs={"path":_path,"cancel":_cancel,"manifest":manifest},
                         name="t02a-worker")
        return _path


def active(path):
    with _lock:
        return _path == path and _thread is not None and _thread.is_alive()


def cancel(path):
    with _lock:
        if _path == path and _thread is not None and _thread.is_alive():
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
