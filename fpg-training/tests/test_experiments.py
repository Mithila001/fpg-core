import copy
import json
import sys
from collections import Counter
from pathlib import Path

import pytest
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapterError
from fpg_training import experiments, presentation

from fpg_core.floor_plan_preprocessing.exceptions import FloorPreparationError


def config():
    return {
        "scenario": {"aspect_ratios": ["1:1"], "target_areas_m2": [100, 144, 196], "minimum_area_m2": 60,
                     "min_area_retention": 0.65, "max_aspect_error_fraction": 0.05, "held_out_fraction": 0.25,
                     "solver_profile": "test"},
        "solver": {"hallway_mode": "solver", "hallway_min": 1, "hallway_max": 3,
                   "initial_time_limit": 3, "workers": 1, "zoning_enabled": True},
        "training": {"seed": 42},
    }


def test_default_profile_copies_and_converts_buffers():
    training = Path(__file__).resolve().parents[1]
    state_path = training.parent / "fpg-lab/fpg_lab/m_series/ma2/data/state.json"
    state_before = json.loads(state_path.read_text(encoding="utf-8"))
    cfg, preset, profile = experiments.load_inputs(training / "configs/default.toml", state_path)
    assert preset["size"] == "medium"
    assert profile["preprocessing"]["required_area_buffer"] == 1500
    assert profile["preprocessing"]["floor_area_buffer"] == 1000
    assert profile["floor_plan_solver"]["initial"]["solver"]["num_search_workers"] == 1
    assert cfg["solver"]["initial_time_limit"] == 20
    assert json.loads(state_path.read_text(encoding="utf-8")) == state_before


def test_v2_catalogue_freezes_prepared_splits_against_full_v1(tmp_path):
    training = Path(__file__).resolve().parents[1]
    state = training.parent / "fpg-lab/fpg_lab/m_series/ma2/data/state.json"
    v1 = experiments.build_catalogue(*experiments.load_inputs(training / "configs/default.toml", state))
    reference = tmp_path / "v1.json"
    experiments.write_json(reference, v1)
    config, preset, profile = experiments.load_inputs(training / "configs/v2.toml", state)
    assert Counter(split for _, _, split in experiments.candidate_pairs(config["scenario"])) == {
        "train": 42, "validation": 7, "test": 7}
    with pytest.raises(ValueError, match="full V1 catalogue"):
        experiments.build_catalogue(config, preset, profile)
    first = experiments.build_catalogue(config, preset, profile, v1_reference=reference)
    assert first == experiments.build_catalogue(config, preset, profile, v1_reference=reference)
    assert first["version"] == 2
    assert first["action_decoder_version"] == experiments.V2_ACTION_DECODER
    rows = first["scenarios"]
    assert len(first["room_ids"]) == 10
    assert len(rows) + len(first["rejected"]) == 56
    assert len({row["id"] for row in rows}) == len(rows)
    assert first["allocation"]["counts"] == Counter(row["split"] for row in rows)
    assert first["allocation"]["v1_overlap_ids"]
    assert not {row["id"] for row in rows if row["split"] == "test"} & {row["id"] for row in v1["scenarios"]}
    assert first["normalization"] == experiments.catalogue_normalization(rows)
    experiments.write_json(reference, dict(v1, scenarios=v1["scenarios"][:-1]))
    with pytest.raises(ValueError, match="full V1 catalogue"):
        experiments.load_v1_reference(reference, profile["project_units_per_meter"])


def test_catalogue_screening_and_split(monkeypatch):
    def prepare(request, profile, **kwargs):
        width = request["floor_limits"]["max_width"]
        # 120 duplicates 100, while 140 is shrunk below the threshold.
        selected = {100: 100, 120: 100, 140: 90}[width]
        return {"input": {"specification": {"floor": {"width": selected, "length": selected}}},
                "coverage": {"minimum_ratio": 0.8}}
    monkeypatch.setattr(experiments, "prepare_generation", prepare)
    preset = {"rooms": [{"id": "bedroom_1"}]}
    first = experiments.build_catalogue(config(), preset, {"project_units_per_meter": 10})
    assert [r["id"] for r in first["scenarios"]] == ["100x100"]
    assert {r["reason"] for r in first["rejected"]} == {"duplicate_prepared_floor", "area_retention_below_threshold"}
    assert first == experiments.build_catalogue(config(), preset, {"project_units_per_meter": 10})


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
    catalogue = experiments.build_catalogue(config(), {"rooms": [{"id": "bedroom_1"}]}, {"project_units_per_meter": 10})
    assert len(catalogue["scenarios"]) == 2
    assert catalogue["rejected"][0]["reason"] == "preparation_failed: floor too small"


def test_area_targets_orientation_and_minimum(monkeypatch):
    cfg = config()
    cfg["scenario"].update(aspect_ratios=["3:4", "4:3"], target_areas_m2=[130], minimum_area_m2=130)
    requests = []

    def prepare(request, profile, **kwargs):
        requests.append(request)
        floor = request["floor_limits"]
        return {"input": {"specification": {"floor": {"width": floor["max_width"], "length": floor["max_length"]}}},
                "coverage": {}}

    monkeypatch.setattr(experiments, "prepare_generation", prepare)
    result = experiments.build_catalogue(cfg, {"rooms": [{"id": "r"}]}, {"project_units_per_meter": 10})
    assert len(result["scenarios"]) == 2
    assert all(row["requested_width"] * row["requested_length"] >= 13000 for row in result["scenarios"])
    assert requests[0]["aspect_ratio"] == 4 / 3
    assert requests[0]["floor_limits"]["max_length"] > requests[0]["floor_limits"]["max_width"]
    assert requests[1]["aspect_ratio"] == 3 / 4
    assert requests[1]["floor_limits"]["max_length"] < requests[1]["floor_limits"]["max_width"]

    def too_small(request, profile, **kwargs):
        return {"input": {"specification": {"floor": {"width": 100, "length": 100}}}, "coverage": {}}
    monkeypatch.setattr(experiments, "prepare_generation", too_small)
    result = experiments.build_catalogue(cfg, {"rooms": [{"id": "r"}]}, {"project_units_per_meter": 10})
    assert all(row["reason"] == "below_experimental_minimum_area" for row in result["rejected"])


def test_expected_tracebacks_are_filtered_and_unexpected_remain():
    import logging

    outcome_filter = presentation._ExpectedSolverOutcome()
    def record(message):
        try:
            raise RuntimeError(message)
        except RuntimeError:
            return logging.LogRecord("fpg_lab.m_series.ma2.pipeline", logging.ERROR, "", 0,
                                     "MA2 execution failed at %s", ("initial",), sys.exc_info())
    assert not outcome_filter.filter(record("unknown: no solution"))
    assert not outcome_filter.filter(record("infeasible: no solution"))
    assert outcome_filter.filter(record("unexpected error"))


def test_expected_solver_outcomes_are_not_counted_as_errors():
    row = {"strategy": "none", "solver_status": "unknown", "first_feasible_seconds": None,
           "passed_critical": None, "total_score": None, "elapsed_seconds": 1,
           "error": {"stage": "initial", "type": "RuntimeError", "message": "unknown: no solution"},
           "evaluation_error": None, "opening_error": None}
    assert experiments.summarize([row])["none"]["errors"] == 0
    row["error"] = {"stage": "initial", "type": "RuntimeError", "message": "unexpected"}
    assert experiments.summarize([row])["none"]["errors"] == 1


def test_unexpected_adapter_failure_is_not_silenced(monkeypatch):
    def prepare(*args, **kwargs):
        try:
            raise RuntimeError("unexpected bug")
        except RuntimeError as exc:
            raise FpgCoreAdapterError("preprocessing failed") from exc

    monkeypatch.setattr(experiments, "prepare_generation", prepare)
    with pytest.raises(FpgCoreAdapterError):
        experiments.build_catalogue(config(), {"rooms": [{"id": "bedroom_1"}]}, {"project_units_per_meter": 10})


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


@pytest.mark.parametrize("version,split", [(1, "held_out"), (2, "validation")])
def test_baseline_outputs_preserve_failures_and_catalogue(monkeypatch, tmp_path, version, split):
    row = {"id": "100x100", "split": split, "viability": "unverified"}
    test = {"id": "110x110", "split": "test", "viability": "unverified"}
    train = {"id": "120x120", "split": "train", "viability": "unverified"}
    catalogue = {"version": version, "scenarios": [row] if version == 1 else [row, test, train],
                 "config": config(), "profile": {
        "floor_plan_solver": {"initial": {"solver": {"num_search_workers": 1}}}}, "room_ids": []}
    if version == 2:
        catalogue["action_decoder_version"] = experiments.V2_ACTION_DECODER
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
    command = ["experiments", "baselines", "--catalogue", str(source), "--output", str(output), "--seeds", "42"]
    if version == 2:
        monkeypatch.setattr(sys, "argv", [*command, "--scenario-ids", test["id"]])
        with pytest.raises(SystemExit):
            experiments.main()
        command.extend(["--scenario-ids", row["id"]])
    monkeypatch.setattr(sys, "argv", command)
    experiments.main()
    records = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    assert len(records) == (3 if version == 1 else 4)
    assert json.loads((output / "viability.json").read_text())["100x100"] == "solved"
    assert json.loads((output / "summary.json").read_text())[split]["none"]["unknown"] == 1
    if version == 1:
        assert json.loads((output / "solved-catalogue.json").read_text())["scenarios"] == [dict(row, viability="solved")]
    else:
        assert json.loads((output / "annotated-catalogue.json").read_text())["scenarios"] == [
            dict(row, viability="solved"), test, train]
        target = tmp_path / "15s.json"
        monkeypatch.setattr(sys, "argv", ["experiments", "rebudget", "--catalogue", str(source),
                                          "--output", str(target), "--initial-time-limit", "15"])
        experiments.main()
        catalogue["config"]["solver"]["initial_time_limit"] = 15
        assert json.loads(target.read_text()) == catalogue
