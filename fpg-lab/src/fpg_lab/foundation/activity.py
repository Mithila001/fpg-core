"""Keep workspace shutdown from interrupting queued or running work."""

from contextlib import contextmanager
from threading import Lock, Thread


class Activity:
    def __init__(self):
        self._lock = Lock()
        self._count = 0
        self._closing = False

    def _begin(self):
        with self._lock:
            if self._closing:
                raise RuntimeError("Workspace is shutting down; reopen it from the dashboard")
            self._count += 1

    def _finish(self):
        with self._lock:
            self._count -= 1

    @contextmanager
    def work(self):
        self._begin()
        try:
            yield
        finally:
            self._finish()

    def submit(self, executor, function, *args):
        self._begin()
        try:
            future = executor.submit(function, *args)
        except BaseException:
            self._finish()
            raise
        future.add_done_callback(lambda _: self._finish())
        return future

    def thread(self, *, target, args, kwargs, name):
        def run():
            try:
                target(*args, **kwargs)
            finally:
                self._finish()

        thread = Thread(target=run, name=name, daemon=False)
        self._begin()
        try:
            thread.start()
        except BaseException:
            self._finish()
            raise
        return thread

    def close_if_idle(self):
        with self._lock:
            if self._count:
                return False
            self._closing = True
            return True


activity = Activity()
