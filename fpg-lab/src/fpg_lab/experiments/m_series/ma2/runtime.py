"""Independent M-A-2 execution and profile ownership."""
import sys
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from threading import RLock

from fpg_lab.foundation.serialization import to_jsonable
from fpg_lab.foundation.core_integration.adapter import FpgCoreAdapter
from fpg_lab.foundation.core_integration.config_codec import CoreConfigCodec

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
            raise RuntimeError("M-A-2 is already open in another process") from exc
        try:
            self.store.recover()
            self.jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ma2")
        except BaseException:
            self._handle.close()
            raise

    def validate_profile(self, payload):
        from .pipeline import validate_profile
        return validate_profile(payload, self.codec)

    def save_profile(self, name, payload, expected=None):
        if "room_sizing" not in payload.get("ma2", {}):
            raise ValueError("M-A-2 requires the local room_sizing configuration")
        if "opening_generation" not in payload["ma2"]:
            raise ValueError("M-A-2 requires an opening_generation configuration")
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
                raise RuntimeError("M-A-2 runtime is closed")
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
