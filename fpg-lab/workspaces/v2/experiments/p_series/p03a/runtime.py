"""Independent P-03-A execution and profile ownership."""
from contextlib import ExitStack
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from threading import RLock

from fpg_lab.foundation.activity import activity
from fpg_lab.foundation.execution import claim_file
from fpg_lab.foundation.serialization import to_jsonable
from infrastructure.core_integration.adapter import FpgCoreAdapter
from infrastructure.core_integration.config_codec import CoreConfigCodec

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
        with ExitStack() as startup:
            startup.enter_context(claim_file(
                self.store.root / ".execution.lock", "P-03-A is already open in another process",
            ))
            self.store.recover()
            self.jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="p03a")
            self._execution = startup.pop_all()

    def validate_profile(self, payload):
        from .pipeline import validate_profile
        return validate_profile(payload, self.codec)

    def save_profile(self, name, payload, expected=None):
        if "room_sizing" not in payload.get("ma2", {}):
            raise ValueError("P-03-A requires the local room_sizing configuration")
        if "opening_generation" not in payload["ma2"]:
            raise ValueError("P-03-A requires an opening_generation configuration")
        if payload["ma2"].get("opening_generation_version") != OPENING_GENERATION_VERSION:
            raise ValueError("Reload the profile to adopt the current opening generation version")
        if payload["ma2"].get("evaluation_version") != EVALUATION_VERSION:
            raise ValueError("Reload the profile to adopt the current evaluation settings")
        payload = {**payload, "ma2": {**payload["ma2"], "room_sizing_version": SIZING_VERSION}}
        validated = self.validate_profile(payload)
        return self.store.save_profile(name, validated.payload, expected)

    def submit(self, function, *args):
        with self._lock:
            if self._closed:
                raise RuntimeError("P-03-A runtime is closed")
            return activity.submit(self.jobs, function, *args)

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
                    self._execution.close()
