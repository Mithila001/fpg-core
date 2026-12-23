"""Shared flagship configuration, cancellation and run persistence."""

from copy import deepcopy
from pathlib import Path
from threading import RLock

from fpg_lab.foundation.configuration import experiment_settings, local_document, write_config
from fpg_lab.foundation.json_storage import read_json, write_json
from fpg_lab.foundation.run_storage import metadata, now, run_path, run_root, write_metadata, write_snapshot
from fpg_lab.foundation.settings import workspace_local

ACTIVE = ("queued", "running", "termination_requested")


class FlagshipStore:
    def __init__(self, source, name, upgrade_profile, upgrade_preset, validate_preset, root, default_profile):
        self.default_profile = default_profile
        self.source = source
        self.experiment = source.name
        self.name = name
        self.upgrade_profile = upgrade_profile
        self.upgrade_preset = upgrade_preset
        self.validate_preset = validate_preset
        self.draft_key = "ma2_preset_draft"
        self.root = Path(root) if root is not None else run_root("p_series", self.experiment).parent
        self.runs = self.root / "runs"
        config_root = self.root if root is not None else workspace_local() / self.experiment
        self.state_path = config_root / "state.toml"
        self.default_state = source / "config" / "state.toml" if root is None else None
        self._lock = RLock()

    def _state(self):
        path = self.state_path
        default = self.default_profile(layered=True)
        original = local_document(path, self.default_state)
        if original is not None:
            state = deepcopy(original)
            state["profiles"] = {name: self.upgrade_profile(profile, default)
                                 for name, profile in state.get("profiles", {"research-default": default}).items()}
            if "presets" in state:
                state["presets"] = {name: self.upgrade_preset(preset) for name, preset in state["presets"].items()}
            draft = state["setup"].get(self.draft_key)
            if isinstance(draft, dict):
                for key in ("request", "expected"):
                    if key in draft:
                        draft[key] = self.upgrade_preset(draft[key])
            if state != original and path.is_file():
                backup = path.parent / "state.pre-room-sizing.json"
                if not backup.exists():
                    write_json(backup, original)
                if any(
                    profile.get("ma2", {}).get("room_sizing_version") != 3
                    or "room_sizing" not in profile.get("ma2", {})
                    for profile in original.get("profiles", {}).values()
                ):
                    generation_backup = path.parent / "state.pre-generation-v3.json"
                    if not generation_backup.exists():
                        write_json(generation_backup, original)
                write_config(path, state)
        else:
            state = {"profiles": {"research-default": default}, "setup": {}}
        if "presets" not in state:
            state["presets"] = {
                "Full": experiment_settings(self.source, "requirements.default.toml"),
                "Average": experiment_settings(self.source, "requirements.average.toml"),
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
            write_config(self.state_path, state)
        return name

    def presets(self):
        with self._lock:
            return self._state()["presets"]

    def save_preset(self, name, request, expected=None):
        name = name.strip()
        if not name or len(name) > 128:
            raise ValueError("Enter a preset name (1–128 characters)")
        payload = self.validate_preset(request)
        with self._lock:
            state = self._state()
            presets = state["presets"]
            if expected is None:
                if name in presets:
                    raise ValueError("A preset with that name already exists")
            elif name not in presets or presets[name] != expected:
                raise ValueError("Preset has changed or was deleted; reload before saving")
            presets[name] = payload
            state["setup"][self.draft_key] = {
                "name": name, "request": payload, "expected": payload,
            }
            write_config(self.state_path, state)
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
            draft = state["setup"].get(self.draft_key) or {}
            if draft.get("name") == name:
                state["setup"].pop(self.draft_key, None)
            write_config(self.state_path, state)

    def setup(self):
        with self._lock:
            return self._state()["setup"]

    def set_setup(self, key, value):
        with self._lock:
            state = self._state()
            state["setup"][key] = value
            write_config(self.state_path, state)

    def _run_path(self, run_id):
        if type(run_id) is not int or run_id < 1:
            raise ValueError("Invalid run ID")
        return run_path(self.runs, run_id)

    def _ids(self):
        return sorted((int(p.name) for p in self.runs.glob("*")
                       if p.is_dir() and p.name.isascii() and p.name.isdecimal()
                       and int(p.name) > 0), reverse=True)

    def _metadata(self, run_id):
        try:
            return metadata(self._run_path(run_id))
        except FileNotFoundError as exc:
            raise ValueError(f"Run {run_id} was not found") from exc

    def create_run(self, snapshot):
        with self._lock:
            run_id = max(self._ids(), default=0) + 1
            path = self._run_path(run_id)
            path.mkdir(parents=True, exist_ok=False)
            timestamp = now()
            write_snapshot(path, snapshot, {"cases": []}, {
                "id": run_id, "status": "queued", "error": None,
                "created_at": timestamp, "updated_at": timestamp,
            })
            return run_id

    def read_run(self, run_id):
        with self._lock:
            path = self._run_path(run_id)
            return {**self._metadata(run_id),
                    "snapshot": read_json(path / "configuration.json"),
                    **read_json(path / "results.zlib")}

    def update_run(self, run_id, *, check_stop=False, **changes):
        with self._lock:
            summary = self._metadata(run_id)
            if check_stop and summary["status"] == "termination_requested":
                raise InterruptedError("Termination requested")
            path = self._run_path(run_id)
            for key in ("status", "error"):
                if key in changes:
                    summary[key] = changes.pop(key)
            if changes:
                result_path = path / "results.zlib"
                result = read_json(result_path)
                result.update(changes)
                write_json(result_path, result)
            write_metadata(path, {**summary, "updated_at": now()})

    def history(self, limit=50):
        with self._lock:
            rows = []
            for run_id in self._ids():
                try:
                    rows.append((run_id, self._metadata(run_id)["status"]))
                except (ValueError, OSError, KeyError):
                    continue
                if len(rows) >= limit:
                    break
            return rows if limit > 0 else []

    def request_stop(self, run_id):
        with self._lock:
            if self._metadata(run_id)["status"] in ("queued", "running"):
                self.update_run(run_id, status="termination_requested")

    def stop_active(self):
        with self._lock:
            for run_id, status in self.history(limit=len(self._ids())):
                if status in ("queued", "running"):
                    self.request_stop(run_id)

    def recover(self):
        with self._lock:
            for run_id, status in self.history(limit=len(self._ids())):
                if status in ACTIVE:
                    self.update_run(run_id, status="interrupted", error={
                        "stage": "startup", "message": f"Previous {self.name} process stopped before completion.",
                    })
