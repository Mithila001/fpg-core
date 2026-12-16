"""Experiment-local JSON persistence. A Runtime owns the process lock."""
import json
import os
import zlib
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

from fpg_lab.core.serialization import to_jsonable
from copy import deepcopy

from .configuration import upgrade_profile
from .presets import upgrade_preset, validate_preset

ROOT = Path(__file__).resolve().parent
ACTIVE = ("queued", "running", "termination_requested")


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


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, root=None):
        self.root = Path(root) if root is not None else ROOT / "data"
        self._lock = RLock()

    def _state(self):
        path = self.root / "state.json"
        default = read_json(ROOT / "configuration.default.json")
        if path.exists():
            original = read_json(path)
            state = deepcopy(original)
            state["profiles"] = {name: upgrade_profile(profile, default)
                                 for name, profile in state["profiles"].items()}
            if "presets" in state:
                state["presets"] = {name: upgrade_preset(preset) for name, preset in state["presets"].items()}
            draft = state["setup"].get("ma2_preset_draft")
            if isinstance(draft, dict):
                for key in ("request", "expected"):
                    if key in draft:
                        draft[key] = upgrade_preset(draft[key])
            if state != original:
                backup = self.root / "state.pre-room-sizing.json"
                if not backup.exists():
                    write_json(backup, original)
                if any(
                    profile.get("ma2", {}).get("room_sizing_version") != 3
                    or "room_sizing" not in profile.get("ma2", {})
                    for profile in original["profiles"].values()
                ):
                    generation_backup = self.root / "state.pre-generation-v3.json"
                    if not generation_backup.exists():
                        write_json(generation_backup, original)
                write_json(path, state)
        else:
            state = {"profiles": {"research-default": default}, "setup": {}}
        if "presets" not in state:
            state["presets"] = {
                "Full": read_json(ROOT / "requirements.default.json"),
                "Average": read_json(ROOT / "requirements.average.json"),
            }
        return state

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

    def presets(self):
        with self._lock:
            return self._state()["presets"]

    def save_preset(self, name, request, expected=None):
        name = name.strip()
        if not name or len(name) > 128:
            raise ValueError("Enter a preset name (1–128 characters)")
        payload = validate_preset(request)
        with self._lock:
            state = self._state()
            presets = state["presets"]
            if expected is None:
                if name in presets:
                    raise ValueError("A preset with that name already exists")
            elif name not in presets or presets[name] != expected:
                raise ValueError("Preset has changed or was deleted; reload before saving")
            presets[name] = payload
            state["setup"]["ma2_preset_draft"] = {
                "name": name, "request": payload, "expected": payload,
            }
            write_json(self.root / "state.json", state)
            return payload

    def delete_preset(self, name, expected):
        with self._lock:
            state = self._state()
            presets = state["presets"]
            if name not in presets or presets[name] != expected:
                raise ValueError("Preset has changed or was deleted; reload before deleting")
            if len(presets) == 1:
                raise ValueError("Keep at least one preset")
            del presets[name]
            draft = state["setup"].get("ma2_preset_draft") or {}
            if draft.get("name") == name:
                state["setup"].pop("ma2_preset_draft", None)
            write_json(self.root / "state.json", state)

    def setup(self):
        with self._lock:
            return self._state()["setup"]

    def set_setup(self, key, value):
        with self._lock:
            state = self._state()
            state["setup"][key] = value
            write_json(self.root / "state.json", state)

    def _run_path(self, run_id):
        if type(run_id) is not int or run_id < 1:
            raise ValueError("Invalid run ID")
        return self.root / "runs" / f"{run_id}.zlib"

    def _ids(self):
        return sorted(
            (int(p.stem) for p in (self.root / "runs").glob("*.zlib")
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
                        "stage": "startup", "message": "Previous M-A-2 process stopped before completion.",
                    })
