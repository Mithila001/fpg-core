"""Experiment-local JSON persistence. A Runtime owns the process lock."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

from fpg_lab.core.serialization import to_jsonable

ROOT = Path(__file__).resolve().parent
ACTIVE = ("queued", "running", "termination_requested")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            json.dump(to_jsonable(value), handle, indent=2, ensure_ascii=False, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, root=None):
        self.root = Path(root) if root is not None else ROOT / "data"
        self._lock = RLock()

    def _state(self):
        path = self.root / "state.json"
        if path.exists():
            return read_json(path)
        return {
            "profiles": {"research-default": read_json(ROOT / "configuration.default.json")},
            "setup": {}, "next_map_id": 1, "maps": {},
        }

    def profiles(self):
        with self._lock:
            return self._state()["profiles"]

    def profile(self, name):
        profiles = self.profiles()
        if name not in profiles:
            raise ValueError(f"Local profile {name!r} was not found")
        return profiles[name]

    def save_profile(self, name, payload, expected=None):
        name = name.strip()
        if not name:
            raise ValueError("Enter a profile name")
        with self._lock:
            state = self._state()
            if name in state["profiles"] and state["profiles"][name] != expected:
                raise ValueError("Profile already exists or has changed; reload before saving")
            state["profiles"][name] = payload
            write_json(self.root / "state.json", state)
        return name

    def setup(self):
        with self._lock:
            return self._state()["setup"]

    def set_setup(self, key, value):
        with self._lock:
            state = self._state()
            state["setup"][key] = value
            write_json(self.root / "state.json", state)

    def maps(self):
        with self._lock:
            return self._state()["maps"]

    def edit_maps(self, operation):
        # Read, compare, mutate and replace under the same lock.
        with self._lock:
            state = self._state()
            result = operation(state)
            write_json(self.root / "state.json", state)
            return result

    def _run_path(self, run_id):
        if type(run_id) is not int or run_id < 1:
            raise ValueError("Invalid run ID")
        return self.root / "runs" / f"{run_id}.json"

    def _ids(self):
        return sorted(
            (int(p.stem) for p in (self.root / "runs").glob("*.json")
             if p.stem.isdigit()), reverse=True
        )

    def create_run(self, snapshot):
        with self._lock:
            run_id = max(self._ids(), default=0) + 1
            timestamp = now()
            write_json(self._run_path(run_id), {
                "id": run_id, "status": "queued", "snapshot": snapshot,
                "cases": [], "error": None, "created_at": timestamp, "updated_at": timestamp,
            })
            return run_id

    def read_run(self, run_id):
        with self._lock:
            path = self._run_path(run_id)
            if not path.exists():
                raise ValueError(f"Run {run_id} was not found")
            return read_json(path)

    def update_run(self, run_id, *, check_stop=False, **changes):
        with self._lock:
            record = self.read_run(run_id)
            if check_stop and record["status"] == "termination_requested":
                raise InterruptedError("Termination requested")
            record.update(changes, updated_at=now())
            write_json(self._run_path(run_id), record)

    def history(self, limit=50):
        with self._lock:
            return [(i, self.read_run(i)["status"]) for i in self._ids()[:limit]]

    def request_stop(self, run_id):
        with self._lock:
            if self.read_run(run_id)["status"] in ("queued", "running"):
                self.update_run(run_id, status="termination_requested")

    def stop_active(self):
        with self._lock:
            for run_id in self._ids():
                self.request_stop(run_id)

    def recover(self):
        with self._lock:
            for run_id in self._ids():
                if self.read_run(run_id)["status"] in ACTIVE:
                    self.update_run(run_id, status="interrupted", error={
                        "stage": "startup", "message": "Previous M-A-1 process stopped before completion.",
                    })
