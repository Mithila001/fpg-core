"""Checks for archive identity, rejection, retries and bounded batches."""

from dataclasses import dataclass
from threading import Event
from types import SimpleNamespace

import numpy as np
from ribs.archives import GridArchive
from test_encoding import prepared

from fpg_lab.experiments.t_series.t01a import runner
from fpg_lab.experiments.t_series.t01a.config import Settings
from fpg_lab.experiments.t_series.t01a.diversity import Measures
from fpg_lab.experiments.t_series.t01a.evaluation import Evaluation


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
    monkeypatch.setattr(runner.storage, "ROOT", tmp_path)
    monkeypatch.setattr(runner.FloorPlanRequest, "model_validate", lambda _: None)

    class Codec:
        fpg_core_version = "test"

        def validate_for_flow(self, _, flow):
            assert flow == "t01a"
            return SimpleNamespace(config_hash="hash", config=None)

    class Adapter:
        def __init__(self, _, extras):
            pass

        def preprocess(self, *_args, **_kwargs):
            return SimpleNamespace(result=source)

    monkeypatch.setattr(runner, "CoreConfigCodec", Codec)
    monkeypatch.setattr(runner, "TrialAdapter", Adapter)
    seen = []

    def evaluate(_adapter, _prepared, raw, number, **kwargs):
        seen.append(kwargs["vector"])
        result = Evaluation(number, kwargs["vector"], raw)
        if number <= 2:
            result.error = {"stage": "scoring", "rejected": True, "message": "test"}
        else:
            result.usable = True
            result.score = 0.0 if number < 5 else float(number)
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
    assert result["version"] == 3
    assert len(result["axes"]) == len(result["dimensions"]) == 7
    assert len(result["elites"][0]["cell"]) == len(result["elites"][0]["measures"]) == 7
    assert seen[0] != seen[2]
    assert result["lifecycle"] == {
        "random_generated": 3, "mutation_generated": 0,
        "random_evaluated": 3, "mutation_evaluated": 0,
        "new": 1, "replaced": 0, "no_improvement": 0, "uncommitted": 0,
    }

    # One failed initialization batch, one successful random batch, then
    # mutations of the only retained elite. Winners are counted per batch.
    tracked = tmp_path / "tracked"
    tracked.mkdir()
    result = runner.run({}, {}, Settings(evaluations=6, batch_size=2), path=tracked)
    rows = list(runner.storage.observations(tracked))
    assert result["lifecycle"] == {
        "random_generated": 4, "mutation_generated": 2,
        "random_evaluated": 4, "mutation_evaluated": 2,
        "new": 1, "replaced": 1, "no_improvement": 2, "uncommitted": 0,
    }
    assert [r["source"] for r in rows] == ["random"] * 4 + ["mutation"] * 2
    assert [r["parent_evaluation_id"] for r in rows] == [None] * 4 + [3, 3]
    assert [r["parent_score"] for r in rows[-2:]] == [0, 0]
    assert [r["batch_id"] for r in rows] == [1, 1, 2, 2, 3, 3]
    assert [r["outcome"] for r in rows] == [
        "rejected", "rejected", "new", "no_improvement", "no_improvement", "replaced"
    ]
    assert result["elites"][0]["evaluation_id"] == 6
    assert [r["evaluation_id"] for r in result["last_batch"]] == [5, 6]
    # Rejected candidates can guide the empty-archive search without entering it.
    @dataclass
    class RejectedScore:
        critical_score: float

    def near_miss(adapter, prepared, raw, number, **kwargs):
        result = evaluate(adapter, prepared, raw, number, **kwargs)
        if number <= 2:
            result.scoring = RejectedScore(critical_score=50.0 + number)
            result.score = 75.0
        return result

    monkeypatch.setattr(runner, "evaluate", near_miss)
    fallback = tmp_path / "fallback"
    fallback.mkdir()
    result = runner.run({}, {}, Settings(evaluations=4, batch_size=2), path=fallback)
    rows = list(runner.storage.observations(fallback))
    assert [r["source"] for r in rows] == ["random", "random", "mutation", "mutation"]
    assert [r["parent_evaluation_id"] for r in rows[-2:]] == [2, 2]
    assert all(r["parent_score_type"] == "critical" for r in rows[-2:])
    assert all(e["evaluation_id"] > 2 for e in result["elites"])
    assert result["best_rejected_critical_score"] == 52.0
    assert result["critical_rejected"] == 2

    def reject_all(adapter, prepared, raw, number, **kwargs):
        result = Evaluation(number, kwargs["vector"], raw)
        result.scoring = RejectedScore(critical_score=50.0 + number)
        result.score = 75.0
        result.error = {"stage": "scoring", "rejected": True, "message": "critical"}
        return result

    monkeypatch.setattr(runner, "evaluate", reject_all)
    empty = tmp_path / "all-rejected"
    empty.mkdir()
    result = runner.run({}, {}, Settings(evaluations=6, batch_size=2), path=empty)
    rows = list(runner.storage.observations(empty))
    assert result["status"] == "no_usable_candidate"
    assert result["evaluated"] == result["critical_rejected"] == 6
    assert result["best_rejected_critical_score"] == 56.0
    assert result["best_rejected_evaluation_id"] == 6
    assert not result["elites"]
    assert [r["source"] for r in rows] == ["random", "random", "mutation", "mutation", "random", "random"]
    assert all(r["outcome"] == "rejected" for r in rows)

    cancelled = Event()
    cancelled.set()
    path = tmp_path / "cancelled"
    path.mkdir()
    result = runner.run({}, {}, Settings(evaluations=3, batch_size=2), path=path, cancel=cancelled)
    assert result["status"] == "cancelled"
    assert result["evaluated"] == 0


def test_operation_lock_excludes_other_runs(monkeypatch, tmp_path):
    import pytest

    from fpg_lab.experiments.t_series.t01a import storage

    monkeypatch.setattr(storage, "ROOT", tmp_path)
    with storage.claim():
        with pytest.raises(RuntimeError, match="active"):
            with storage.claim():
                pass


def test_evaluation_stops_between_stages():
    from fpg_lab.experiments.t_series.t01a.evaluation import evaluate

    source = prepared()
    raw, _ = runner.Encoding(source).decode([1, 1, 3, 3, 2, 2, 1, 2, 1])

    class Adapter:
        def run_circulation(self, *_args, **_kwargs):
            return SimpleNamespace(result=SimpleNamespace(candidate=raw))

    record = evaluate(Adapter(), source, raw, 1, stop=lambda: "cancelled")
    assert record.refined is raw
    assert record.error == {"stage": "specification", "interrupted": True, "message": "cancelled"}
