from fpg_lab.foundation.configuration import read_config
from fpg_lab.experiments.m_series.ma2 import pipeline
"""Exercise the direct workflow, including real preprocessing and immutable retries."""
from dataclasses import dataclass
from time import monotonic, sleep

import pytest

from fpg_core.domain import FloorPlan, Point, Polygon, RoomType
from fpg_core.floor_plan_solver import SeedSource
from fpg_lab.experiments.m_series.ma2 import flow
from fpg_lab.experiments.m_series.ma2.export import export_stage
from fpg_lab.experiments.m_series.ma2.preprocessing import hallway_selection
from fpg_lab.experiments.m_series.ma2.runtime import Runtime
from fpg_lab.experiments.m_series.ma2.storage import ROOT, read_json


@dataclass
class Result:
    solved: bool = True
    status: str = "success"
    floor_plan: FloorPlan | None = None
    total_score: float = 90


@dataclass
class Execution:
    result: Result


def empty_plan():
    return FloorPlan(Polygon((Point(0, 0), Point(100, 0), Point(100, 100), Point(0, 100))), [])


class Adapter:
    def __init__(self, config):
        self.config = config

    def execution_mode(self, **_):
        return None

    def post_process_floor_plan(self, *_, **__):
        return Execution(Result(floor_plan=empty_plan()))

    def generate_floor_plan_openings(self, plan, **_):
        return Execution(Result(status="optimal", floor_plan=plan))

    def score_completed_floor_plan(self, *_, **__):
        return Execution(Result())


def wait(runtime, run_id):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        record = runtime.store.read_run(run_id)
        if record["status"] not in ("queued", "running"):
            return record
        sleep(0.02)
    raise AssertionError("Run did not finish")


def test_hallway_selection():
    assert hallway_selection("fixed", 10, 1, 10, 19) == 10
    assert hallway_selection("random", 1, 10, 10, 19) == 10
    assert hallway_selection("solver", 1, 1, 3, 19) == 3
    assert hallway_selection("random", 1, 1, 10, 19) == hallway_selection("random", 1, 1, 10, 19)
    for count in (0, 11, True):
        with pytest.raises(ValueError):
            hallway_selection("fixed", count, 1, 10, 19)
    with pytest.raises(ValueError):
        hallway_selection("random", 1, 5, 2, 19)


@pytest.mark.parametrize("outcomes", [(False, True, False), (False, False, False)])
@pytest.mark.parametrize("choice", ["a", "b"])
def test_refinement_failures_keep_latest_plan(tmp_path, monkeypatch, outcomes, choice):
    from fpg_core.floor_plan_solver import SolverStatus

    plans = [empty_plan() for _ in range(4)]
    seeds = []
    steps = []
    profiles = []
    def solve(request, **_):
        index = len(seeds) % 4
        seeds.append(request.existing_floor_plan)
        steps.append(request.config.preparation.coordinate_step)
        profiles.append(request.config)
        solved = index == 0 or outcomes[index - 1]
        return Execution(Result(solved=solved, status=SolverStatus.FEASIBLE if solved else SolverStatus.UNKNOWN,
                                floor_plan=plans[index] if solved else None))

    used = []
    class RecordingAdapter(Adapter):
        def post_process_floor_plan(self, spec, plan, **kwargs):
            used.append(plan)
            return super().post_process_floor_plan(spec, plan, **kwargs)

    monkeypatch.setattr(pipeline, "generate_floor_plan", solve)
    runtime = Runtime(tmp_path, adapter_factory=RecordingAdapter)
    try:
        profile = runtime.store.profile("research-default")
        profile["floor_plan_solver"]["refinement_b"]["preparation"]["coordinate_step"] = 3
        profile["floor_plan_solver"]["refinement_b"]["solver"]["max_time_seconds"] = 7
        profile["floor_plan_solver"]["refinement_b"]["seed"]["position_tolerance"] = 9
        runtime.save_profile("grid-test", profile)
        run_id = flow.start(runtime, read_config(ROOT / "requirements.default.toml"),
                            hallway_count=2, refinement_rounds=3, random_seed=19,
                            configuration_id="grid-test", refinement_choice=choice)
        record = wait(runtime, run_id)
        assert record["status"] == "completed", record["error"]
        assert steps == [2] + [1 if choice == "a" else 3] * 3
        assert profiles[1] == profiles[2] == profiles[3]
        if choice == "b":
            assert profiles[1].solver.max_time_seconds == 7
            assert profiles[1].seed.position_tolerance == 9
        assert record["snapshot"]["refinement_choice"] == choice
        assert record["snapshot"]["effective_solver"]["refinement"]["preparation"]["coordinate_step"] == steps[1]
        assert seeds[1] is plans[0]
        assert seeds[2] is plans[0]
        assert seeds[3] is (plans[2] if outcomes[1] else plans[0])
        assert used[0] is (plans[2] if outcomes[1] else plans[0])
        assert len(record["cases"][0]["stages"]) == 6
        assert record["cases"][0]["scoring"] is not None
        retry = wait(runtime, flow.retry(runtime, run_id))
        assert retry["snapshot"] == record["snapshot"]
        assert retry["status"] == "completed"
        assert [item.preparation.coordinate_step for item in profiles[5:]] == [steps[1]] * 3
    finally:
        runtime.close()


def test_preparation_and_pipeline_retry(tmp_path, monkeypatch):
    calls = []
    def solve(request, **kwargs):
        calls.append((request, kwargs))
        return Execution(Result(floor_plan=empty_plan()))
    monkeypatch.setattr(pipeline, "generate_floor_plan", solve)
    runtime = Runtime(tmp_path, adapter_factory=Adapter)
    try:
        request = read_config(ROOT / "requirements.default.toml")
        run_id = flow.start(runtime, request, hallway_count=2, refinement_rounds=1, random_seed=19)
        record = wait(runtime, run_id)
        assert record["status"] == "completed", record["error"]
        case = record["cases"][0]
        assert [s["name"] for s in case["stages"]] == ["Initial", "Refinement 1", "Post-process", "Openings"]
        assert case["opening_status"] == "optimal"
        assert case["scoring_basis"] == "openings"
        assert case["evaluation_status"] == "completed"
        assert case["evaluation_duration_ms"] >= 0
        assert case["scoring"]["result"]["total_score"] == 90
        initial, options = calls[0]
        assert not initial.candidate_hints
        assert initial.config.seed.source is SeedSource.NONE
        assert initial.config.solver.random_seed == 19
        halls = [r for r in initial.specification.rooms if r.room_type is RoomType.HALLWAY]
        assert len(halls) == 2
        floor_area = initial.specification.floor.width * initial.specification.floor.length
        assert all((h.size.min_width, h.size.max_width, h.size.min_area) == (10, 12, 120) for h in halls)
        assert all(h.size.max_area == floor_area for h in halls)
        for request, _ in calls[:2]:
            dimensions = next(use.settings for use in request.config.hard_constraints
                              if use.key == "hallway_dimensions")
            assert "maximum_length" not in dimensions
        assert options["registry"].hard["room_relations"].__class__.__module__.endswith("ma2.constraints")
        assert calls[1][0].config.seed.source is SeedSource.EXISTING_FLOOR_PLAN
        snapshot = record["snapshot"]
        assert snapshot["refinement_choice"] == "a"
        assert "maps" not in snapshot
        assert snapshot["coverage"]["required_area_buffer"] == 500
        assert snapshot["coverage"]["floor_area_buffer"] == 1000
        assert snapshot["coverage"]["minimum_ratio"] == .8
        for stage in snapshot["effective_solver"].values():
            rule = next(use for use in stage["hard_constraints"] if use["key"] == "room_relations")
            assert rule["settings"]["veranda_living_minimum_overlap"] == 14
        assert export_stage(record, case, case["stages"][-1])["source"]["experiment"] == "ma2"
        retry_id = flow.retry(runtime, run_id)
        retried = wait(runtime, retry_id)
        assert retried["snapshot"] == snapshot
        assert retried["status"] == "completed", retried["error"]
    finally:
        runtime.close()


def test_failed_run_analysis_uses_original_snapshot(tmp_path, monkeypatch):
    from fpg_core.floor_plan_solver import InfeasibilityAnalysis, SolverStatus
    from fpg_lab.experiments.m_series.ma2 import diagnostics

    monkeypatch.setattr(
        pipeline, "generate_floor_plan",
        lambda *_args, **_kwargs: Execution(Result(solved=False, status="infeasible")),
    )
    # The flow's error message is a field of the actual Core result.
    monkeypatch.setattr(Result, "message", "No solution", raising=False)
    calls = []

    def analyze(request, **kwargs):
        calls.append((request, kwargs))
        return InfeasibilityAnalysis(
            SolverStatus.INFEASIBLE, ("minimum_coverage",),
            ("minimum_coverage",), (), 0.01, "Sufficient group",
        )

    monkeypatch.setattr(diagnostics, "analyze_infeasibility", analyze)
    runtime = Runtime(tmp_path, adapter_factory=Adapter)
    try:
        run_id = flow.start(
            runtime, read_config(ROOT / "requirements.average.toml"),
            hallway_count=2, random_seed=42, retry_until_feasible=True,
        )
        record = wait(runtime, run_id)
        assert record["status"] == "failed"
        assert len(record["cases"][0]["attempts"]) == 1
        assert diagnostics.diagnostic_target(record)["status"] == "infeasible"
        result = diagnostics.analyze_run(runtime, run_id, 15)
        assert result["result"]["conflicting_constraints"] == ["minimum_coverage"]
        request, options = calls[0]
        assert request.config.solver.random_seed == 42
        assert not request.candidate_hints
        assert options["max_time_seconds"] == 15
        assert all(
            getattr(type(options["registry"].get_hard(use.key)), "supports_assumptions", False)
            for use in request.config.hard_constraints
        )
        persisted = runtime.store.read_run(run_id)
        assert persisted["snapshot"] == record["snapshot"]
        assert persisted["status"] == "failed"
        assert persisted["infeasibility_analysis"] == result
    finally:
        runtime.close()


@pytest.mark.parametrize("status", ["unknown", "model_invalid"])
def test_unproven_or_invalid_run_is_not_diagnosable(status):
    from fpg_lab.experiments.m_series.ma2.diagnostics import diagnostic_target, solver_outcomes

    case = {
        "status": "failed", "attempts": [{"status": status, "seed": 1}],
        "stages": [], "error": {"stage": "initial"},
    }
    record = {"status": "failed", "snapshot": {"workflow_version": 2}, "cases": [case]}
    assert solver_outcomes(case)[-1]["status"] == status
    assert diagnostic_target(record) is None


def test_solver_range_and_count_independent_floor(tmp_path):
    runtime = Runtime(tmp_path)
    try:
        request = read_config(ROOT / "requirements.average.toml")
        fixed = flow.prepare(runtime, request, hallway_count=1, random_seed=7)
        optional = flow.prepare(runtime, request, hallway_mode="solver", hallway_min=1,
                                hallway_max=3, random_seed=7)
        assert fixed["input"]["specification"]["floor"] == optional["input"]["specification"]["floor"]
        assert fixed["coverage"]["minimum_ratio"] == optional["coverage"]["minimum_ratio"] == .8
        assert optional["hallway_selection"]["selected"] is None
        assert optional["effective_solver"]["initial"]["hallway_count_range"] == [1, 3]
        assert optional["effective_solver"]["refinement"]["hallway_count_range"] is None
        halls = [r for r in optional["input"]["specification"]["rooms"] if r["room_type"] == "hallway"]
        assert len(halls) == 3
        floor = optional["input"]["specification"]["floor"]
        assert all(r["size"]["max_area"] == floor["width"] * floor["length"] for r in halls)
        selection = optional["hallway_selection"]
        assert "maximum_length" not in selection
        assert selection["reference_length"] == 30
        assert selection["reference_area_per_hallway"] == 360
        assert selection["reference_total_area"] == 1080
        for stage in optional["effective_solver"].values():
            dimensions = next(use["settings"] for use in stage["hard_constraints"]
                              if use["key"] == "hallway_dimensions")
            assert "maximum_length" not in dimensions
            assert dimensions["horizontal_span_ratio"] == dimensions["vertical_span_ratio"] == .5

        # Historical retries retain the previously recorded category limit.
        config = runtime.validate_profile(optional["configuration"]).config
        legacy_selection = {**selection, "maximum_length": 30}
        for profile in flow.effective_profiles(config, .8, selection=legacy_selection):
            dimensions = next(use.settings for use in profile.hard_constraints
                              if use.key == "hallway_dimensions")
            assert dimensions["maximum_length"] == 30
    finally:
        runtime.close()


def test_default_refinement_b_and_invalid_choice(tmp_path):
    from copy import deepcopy

    document = read_config(ROOT / "configuration.default.toml")
    stages = document["floor_plan_solver"]
    expected = deepcopy(stages["refinement_a"])
    expected["name"] = "refinement_b"
    expected["solver"]["max_time_seconds"] = 5
    expected["seed"]["position_tolerance"] = 10
    assert stages["refinement_b"] == expected
    runtime = Runtime(tmp_path)
    try:
        with pytest.raises(ValueError, match="Refinement profile"):
            flow.prepare(runtime, read_config(ROOT / "requirements.average.toml"), refinement_choice="c")
    finally:
        runtime.close()


def test_opening_failure_preserves_post_processed_geometry(tmp_path, monkeypatch):
    class FailingOpenings(Adapter):
        def generate_floor_plan_openings(self, plan, **_):
            raise RuntimeError("opening test failure")

    monkeypatch.setattr(pipeline, "generate_floor_plan",
                        lambda *_args, **_kwargs: Execution(Result(floor_plan=empty_plan())))
    runtime = Runtime(tmp_path, adapter_factory=FailingOpenings)
    try:
        record = wait(runtime, flow.start(runtime, read_config(ROOT / "requirements.default.toml"),
                                          hallway_count=2, random_seed=19))
        case = record["cases"][0]
        assert record["status"] == "completed"
        assert case["opening_status"] == "error"
        assert case["scoring_basis"] == "geometry"
        assert case["evaluation_status"] == "unavailable"
        assert case["scoring"] is None
        assert case["stages"][-2]["name"] == "Post-process"
        assert case["stages"][-2]["data"]["result"]["floor_plan"] is not None
        assert case["stages"][-1]["data"]["result"]["floor_plan"] is None
    finally:
        runtime.close()
