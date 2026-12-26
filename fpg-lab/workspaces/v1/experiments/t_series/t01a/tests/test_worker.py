"""Guard the UI/worker import order that avoids a partial pandas module."""

from types import SimpleNamespace

from experiments.t_series.t01a import worker
from experiments.t_series.t01a.config import Settings


def test_pandas_ready_before_worker_start(monkeypatch, tmp_path):
    events = []
    monkeypatch.setattr(worker, "_thread", None)
    monkeypatch.setattr(worker, "_cancel", None)
    monkeypatch.setattr(worker, "_active_path", None)
    monkeypatch.setattr(worker, "import_module", lambda name: events.append(name))
    monkeypatch.setattr(worker.storage, "create", lambda: tmp_path)
    monkeypatch.setattr(worker.storage, "snapshot", lambda *args, **kwargs: None)
    def start_thread(**kwargs):
        events.append("start")
        return SimpleNamespace()

    monkeypatch.setattr(worker.activity, "thread", start_thread)
    assert worker.start({}, {}, Settings(), {}) == tmp_path
    assert events == ["pandas", "start"]
