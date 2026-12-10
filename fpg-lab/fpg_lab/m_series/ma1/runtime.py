"""Independent M-A-1 execution and profile ownership."""
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import RLock

from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec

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
        # Reuse the shared codec's initial solve/refinement/post-processing/scoring
        # mapping (including the existing no-openings scoring policy).
        return self.codec.validate_for_flow(payload, "e02a")

    def save_profile(self, name, payload, expected=None):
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
