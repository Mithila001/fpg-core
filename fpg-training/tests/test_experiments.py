import copy
import json
import sys

import pytest
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapterError
from fpg_training import experiments

from fpg_core.floor_plan_preprocessing.exceptions import FloorPreparationError


def config():
    return {
        "scenario": {"aspect_ratios": ["1:1"], "widths": [100, 120, 140],
                     "min_area_retention": 0.65, "max_aspect_error_fraction": 0.05, "held_out_fraction": 0.25,
                     "solver_profile": "test"},
        "solver": {"hallway_mode": "solver", "hallway_min": 1, "hallway_max": 3,
                   "initial_time_limit": 3},
        "training": {"seed": 42},
    }


def test_catalogue_screening_and_split(monkeypatch):
    def prepare(request, profile, **kwargs):
        width = request["floor_limits"]["max_width"]
        # 120 duplicates 100, while 140 is shrunk below the threshold.
        selected = {100: 100, 120: 100, 140: 90}[width]
        return {"input": {"specification": {"floor": {"width": selected, "length": selected}}},
                "coverage": {"minimum_ratio": 0.8}}
    monkeypatch.setattr(experiments, "prepare_generation", prepare)
    preset = {"rooms": [{"id": "bedroom_1"}]}
    first = experiments.build_catalogue(config(), preset, {})
    assert [r["id"] for r in first["scenarios"]] == ["100x100"]
    assert {r["reason"] for r in first["rejected"]} == {"duplicate_prepared_floor", "area_retention_below_threshold"}
    assert first == experiments.build_catalogue(config(), preset, {})


def test_wrapped_preprocessing_failure_is_rejected(monkeypatch):
    def prepare(request, profile, **kwargs):
        width = request["floor_limits"]["max_width"]
        if width == 100:
            try:
                raise FloorPreparationError("floor too small")
            except FloorPreparationError as exc:
                raise FpgCoreAdapterError("preprocessing failed") from exc
        return {"input": {"specification": {"floor": {"width": width, "length": width}}},
                "coverage": {}}

    monkeypatch.setattr(experiments, "prepare_generation", prepare)
    catalogue = experiments.build_catalogue(config(), {"rooms": [{"id": "bedroom_1"}]}, {})
    assert len(catalogue["scenarios"]) == 2
    assert catalogue["rejected"][0]["reason"] == "preparation_failed: floor too small"


def test_unexpected_adapter_failure_is_not_silenced(monkeypatch):
    def prepare(*args, **kwargs):
        try:
            raise RuntimeError("unexpected bug")
        except RuntimeError as exc:
            raise FpgCoreAdapterError("preprocessing failed") from exc

    monkeypatch.setattr(experiments, "prepare_generation", prepare)
    with pytest.raises(FpgCoreAdapterError):
        experiments.build_catalogue(config(), {"rooms": [{"id": "bedroom_1"}]}, {})


def test_hints_are_reproducible_and_bounded():
    ids = ["one", "two", "three"]
    floor = {"width": 100, "length": 150}
    assert experiments.hints("none", ids, floor, 1) is None
    for strategy in ("random", "grid"):
        points = experiments.hints(strategy, ids, floor, 1)
        assert points == experiments.hints(strategy, ids, floor, 1)
        assert set(points) == set(ids)
        assert all(0 <= x <= 100 and 0 <= y <= 150 for x, y in points.values())


def test_baselines_share_prepared_scenario_and_capture_feedback(monkeypatch):
    cat = {"config": config(), "profile": {}, "room_ids": ["room"]}
    row = {"id": "100x100", "width": 100, "length": 100, "split": "train", "request": {}}
    snapshot = {"input": {"specification": {"floor": {"width": 100, "length": 100}}}}
    monkeypatch.setattr(experiments, "prepare_generation", lambda *a, **kw: copy.deepcopy(snapshot))
    seen = []
    def execute(snap, **kwargs):
        seen.append((snap, kwargs["hint_points"]))
        return {"status": "completed", "attempts": [{"status": "feasible", "duration_ms": 100,
                "details": {"first_feasible_seconds": 0.05}}],
                "evaluation_status": "completed", "evaluation": {"result": {"passed_critical": True, "total_score": 90}}}
    monkeypatch.setattr(experiments, "execute_generation", execute)
    records = [experiments.run_case(cat, row, 42, strategy) for strategy in ("none", "random", "grid")]
    assert all(record["first_feasible_seconds"] == 0.05 and record["passed_critical"] for record in records)
    assert seen[0][1] is None and seen[1][1] != seen[2][1]
    assert all(value["feasible"] == 1 for value in experiments.summarize(records).values())


def test_baseline_outputs_preserve_failures_and_solved_catalogue(monkeypatch, tmp_path):
    row = {"id": "100x100", "split": "held_out"}
    catalogue = {"scenarios": [row], "config": {}, "profile": {}, "room_ids": []}
    source = tmp_path / "input.json"
    source.write_text(json.dumps(catalogue), encoding="utf-8")
    output = tmp_path / "results"

    def run_case(catalogue, row, seed, strategy):
        return {"scenario_id": row["id"], "split": row["split"], "seed": seed,
                "strategy": strategy, "solver_status": "feasible" if strategy == "grid" else "unknown",
                "first_feasible_seconds": 1.0 if strategy == "grid" else None,
                "passed_critical": None, "total_score": None, "error": None,
                "evaluation_error": None, "opening_error": None, "elapsed_seconds": 2}

    monkeypatch.setattr(experiments, "run_case", run_case)
    monkeypatch.setattr(sys, "argv", ["experiments", "baselines", "--catalogue", str(source),
                                      "--output", str(output), "--seeds", "42"])
    experiments.main()
    records = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    assert len(records) == 3
    assert json.loads((output / "viability.json").read_text())["100x100"] == "solved"
    assert json.loads((output / "solved-catalogue.json").read_text())["scenarios"][0]["split"] == "held_out"
    assert json.loads((output / "summary.json").read_text())["held_out"]["none"]["unknown"] == 1
