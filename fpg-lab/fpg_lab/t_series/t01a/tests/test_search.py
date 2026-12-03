"""Checks for archive identity, rejection, retries and bounded batches."""

from threading import Event
from types import SimpleNamespace

import numpy as np
from ribs.archives import GridArchive
from test_encoding import prepared

from fpg_lab.t_series.t01a import runner
from fpg_lab.t_series.t01a.config import Settings
from fpg_lab.t_series.t01a.diversity import Measures
from fpg_lab.t_series.t01a.evaluation import Evaluation


def test_archive_sentinel_zero_replacement_and_identity():
    archive = GridArchive(
        solution_dim=1,
        dims=[3],
        ranges=[(-1, 1)],
        threshold_min=-1,
        learning_rate=1,
        extra_fields={"evaluation_id": ((), np.int64)},
    )
    archive.add(
        np.array([[1.0], [2.0], [3.0]]),
        np.array([-1.0, 0.0, 10.0]),
        np.array([[0.0], [-0.8], [0.8]]),
        evaluation_id=np.array([-1, 2, 3]),
    )
    archive.add(
        np.array([[4.0], [5.0]]),
        np.array([10.0, 20.0]),
        np.array([[0.8], [-0.8]]),
        evaluation_id=np.array([4, 5]),
    )
    data = archive.data(["evaluation_id", "objective"], return_type="dict")
    assert dict(zip(data["evaluation_id"], data["objective"], strict=True)) == {3: 10.0, 5: 20.0}


def test_retries_budget_and_cancellation(monkeypatch, tmp_path):
    source = prepared()
    monkeypatch.setattr(runner.FloorPlanRequest, "model_validate", lambda _: None)

    class Codec:
        fpg_core_version = "test"

        def validate_payload(self, _):
            return SimpleNamespace(config_hash="hash", config=None)

    class Adapter:
        def __init__(self, _):
            pass

        def preprocess(self, *_args, **_kwargs):
            return SimpleNamespace(result=source)

    monkeypatch.setattr(runner, "CoreConfigCodec", Codec)
    monkeypatch.setattr(runner, "FpgCoreAdapter", Adapter)
    seen = []

    def evaluate(_adapter, _prepared, raw, number, **kwargs):
        seen.append(kwargs["vector"])
        result = Evaluation(number, kwargs["vector"], raw)
        if number <= 2:
            result.error = {"stage": "scoring", "rejected": True, "message": "test"}
        else:
            result.usable = True
            result.score = 0.0
            result.measures = Measures(0.0, 0.0, 1, True)
            result.refined = raw
        return result

    monkeypatch.setattr(runner, "evaluate", evaluate)
    path = tmp_path / "run"
    path.mkdir()
    result = runner.run({}, {}, Settings(evaluations=3, batch_size=2), path=path)
    assert (result["evaluated"], result["rejected"], result["usable"]) == (3, 2, 1)
    assert result["empty_retries"] == 1
    assert result["elites"][0]["evaluation_id"] == 3
    assert result["elites"][0]["score"] == 0
    assert seen[0] != seen[2]
    cancelled = Event()
    cancelled.set()
    path = tmp_path / "cancelled"
    path.mkdir()
    result = runner.run({}, {}, Settings(evaluations=3, batch_size=2), path=path, cancel=cancelled)
    assert result["status"] == "cancelled"
    assert result["evaluated"] == 0


def test_operation_lock_excludes_other_runs(monkeypatch, tmp_path):
    import pytest

    from fpg_lab.t_series.t01a import storage

    monkeypatch.setattr(storage, "ROOT", tmp_path)
    with storage.claim():
        with pytest.raises(RuntimeError, match="active"):
            with storage.claim():
                pass


def test_evaluation_stops_between_stages():
    from fpg_lab.t_series.t01a.evaluation import evaluate

    source = prepared()
    raw, _ = runner.Encoding(source).decode([1, 1, 3, 3, 2, 2, 1, 2, 1])

    class Adapter:
        def run_circulation(self, *_args, **_kwargs):
            return SimpleNamespace(result=SimpleNamespace(candidate=raw))

    record = evaluate(Adapter(), source, raw, 1, stop=lambda: "cancelled")
    assert record.refined is raw
    assert record.error == {"stage": "specification", "interrupted": True, "message": "cancelled"}
