"""Independent M-A-1 execution and profile ownership."""
import sys
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from threading import RLock

from fpg_lab.core.serialization import to_jsonable
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec

from .configuration import EVALUATION_VERSION, OPENING_GENERATION_VERSION
from .openings import decode_opening_config
from .preprocessing import coverage_settings, hallway_widths
from .sizing import SIZING_VERSION, compile_profile, without_derived_fields
from .storage import Store


class Runtime:
    def __init__(self, root=None, *, codec=None, adapter_factory=FpgCoreAdapter):
        self.store = Store(root)
        self.codec = codec or CoreConfigCodec()
        self.adapter_factory = adapter_factory
        self._closed = False
        self._lock = RLock()
        self.store.root.mkdir(parents=True, exist_ok=True)
        self._handle = (self.store.root / ".execution.lock").open("a+b")
        try:
            self._handle.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._handle.close()
            raise RuntimeError("M-A-1 is already open in another process") from exc
        try:
            self.store.recover()
            self.jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ma1")
        except BaseException:
            self._handle.close()
            raise

    def validate_profile(self, payload):
        local_sizing = "room_sizing" in payload.get("ma1", {})
        # Legacy profiles embedded in historical run snapshots still decode
        # exactly as before; only active profiles use the new source document.
        compiled = compile_profile(payload) if local_sizing else payload
        settings = coverage_settings(payload)
        validated = self.codec.validate_for_flow(compiled, "ma1")
        profiles = validated.config.floor_plan_solver
        widths = hallway_widths(profiles.initial)
        for profile in (profiles.initial, profiles.refinement_a, profiles.refinement_b):
            if hallway_widths(profile) != widths:
                raise ValueError("All M-A-1 stages must use the same hallway width limits")
            keys = {use.key for use in profile.hard_constraints}
            if not {"room_relations", "hallway_connectivity"} <= keys:
                raise ValueError("M-A-1 requires room relationships and hallway connectivity")
            if "fully_shared_wall" in keys:
                raise ValueError("M-A-1 shared-wall coverage is a soft constraint")
        normalized = {**validated.payload, "ma1": settings}
        if local_sizing:
            normalized["ma1"]["room_sizing"] = payload["ma1"]["room_sizing"]
            if "veranda_side_exposure" in payload["ma1"]:
                normalized["ma1"]["veranda_side_exposure"] = payload["ma1"]["veranda_side_exposure"]
            if "room_sizing_version" in payload["ma1"]:
                normalized["ma1"]["room_sizing_version"] = payload["ma1"]["room_sizing_version"]
            normalized = without_derived_fields(normalized)
        if "evaluation_version" in payload["ma1"]:
            evaluation_version = payload["ma1"]["evaluation_version"]
            if type(evaluation_version) is not int or evaluation_version not in (1, 2, EVALUATION_VERSION):
                raise ValueError("Unsupported M-A-1 evaluation version")
            normalized["ma1"]["evaluation_version"] = evaluation_version
            if not compiled["floor_plan_scoring"].get("critical_gates_only"):
                raise ValueError("M-A-1 architectural evaluation requires gate-only scoring")
        resolved = validated.config
        if "opening_generation" in payload["ma1"]:
            opening_config = decode_opening_config(payload["ma1"]["opening_generation"])
            # Keep the MA1 policy independent from shared Lab profiles.
            normalized["ma1"]["opening_generation"] = to_jsonable(opening_config)
            resolved = replace(resolved, openings=opening_config)
            version = payload["ma1"].get("opening_generation_version", 1)
            if type(version) is not int or version not in (1, OPENING_GENERATION_VERSION):
                raise ValueError("Unsupported M-A-1 opening generation version")
            if version == OPENING_GENERATION_VERSION:
                normalized["ma1"]["opening_generation_version"] = version
                # Derive the geometry requirement from the configured front door.
                # Older snapshots intentionally retain the original 10-unit rule.
                main = opening_config.main_entrance_policy
                overlap = max(14, main.minimum_shared_wall,
                              main.door_width + 2 * main.minimum_clearance) if main else 14
                catalog = resolved.floor_plan_solver
                stages = {}
                for name in ("initial", "refinement_a", "refinement_b"):
                    profile = getattr(catalog, name)
                    stages[name] = replace(profile, hard_constraints=tuple(
                        replace(use, settings={**use.settings, "veranda_living_minimum_overlap": overlap})
                        if use.key == "room_relations" else use
                        for use in profile.hard_constraints
                    ))
                resolved = replace(resolved, floor_plan_solver=replace(catalog, **stages))
        return replace(validated, config=resolved, payload=normalized,
                       config_hash=self.codec.hash_payload(normalized))

    def save_profile(self, name, payload, expected=None):
        if "room_sizing" not in payload.get("ma1", {}):
            raise ValueError("M-A-1 requires the local room_sizing configuration")
        if "opening_generation" not in payload["ma1"]:
            raise ValueError("M-A-1 requires an opening_generation configuration")
        if payload["ma1"].get("opening_generation_version") != OPENING_GENERATION_VERSION:
            raise ValueError("Reload the profile to adopt the current opening generation version")
        if payload["ma1"].get("evaluation_version") != EVALUATION_VERSION:
            raise ValueError("Reload the profile to adopt the current evaluation settings")
        payload = {**payload, "ma1": {**payload["ma1"], "room_sizing_version": SIZING_VERSION}}
        validated = self.validate_profile(payload)
        return self.store.save_profile(name, validated.payload, expected)

    def submit(self, function, *args):
        with self._lock:
            if self._closed:
                raise RuntimeError("M-A-1 runtime is closed")
            return self.jobs.submit(function, *args)

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self.store.stop_active()
            finally:
                try:
                    self.jobs.shutdown(wait=True)
                finally:
                    self._handle.close()
