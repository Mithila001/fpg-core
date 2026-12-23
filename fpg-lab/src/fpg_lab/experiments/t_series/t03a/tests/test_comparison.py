from copy import deepcopy
import asyncio

from fpg_lab.experiments.t_series.t03a import comparison
from fpg_lab.experiments.t_series.t03a.comparison import MODES, aggregate


def test_aggregate_keeps_failed_runs_in_rates():
    runs = [
        {"duration": 2, "outcome": {
            "status": "completed",
            "attempts": [{"status": "feasible", "details": {"first_feasible_seconds": 0.5}}],
            "evaluation": {"result": {"passed_critical": True, "total_score": 80}},
        }},
        {"duration": 4, "outcome": {
            "status": "failed", "attempts": [{"status": "unknown", "details": None}],
            "evaluation": None,
        }},
    ]
    result = aggregate(runs)
    assert result["feasibility_rate"] == result["valid_rate"] == 0.5
    assert result["score_count"] == 1 and result["score_stddev"] is None
    assert result["first_mean"] == 0.5 and result["duration_mean"] == 3


def test_modes_change_only_zoning_and_hints(monkeypatch):
    settings = {"hallway_count": {"min": 1, "max": 3}}
    saved = {"specification_id": "identity", "specification": {"floor": {}},
             "size": "medium", "points": [{"room_id": "room_1", "x": 2, "y": 3}],
             "result": {"score": 80}}
    system = {
        "floor_plan_solver": {
            "initial": {"solver": {"max_time_seconds": 2, "num_search_workers": 1},
                        "hard_constraints": [{"key": "room_zoning", "settings": {"enabled": True}},
                                             {"key": "geometry", "settings": {}}],
                        "seed": {"source": "none", "require_source": False, "apply_hints": False}},
            "refinement_a": {"solver": {"max_time_seconds": 2, "num_search_workers": 1},
                             "hard_constraints": [{"key": "room_zoning", "settings": {"enabled": True}}]},
            "refinement_b": {"solver": {"max_time_seconds": 2, "num_search_workers": 1},
                             "hard_constraints": [{"key": "room_zoning", "settings": {"enabled": True}}]},
        }
    }
    monkeypatch.setattr(comparison, "system_settings", lambda: deepcopy(system))
    monkeypatch.setattr(comparison, "specification_identity", lambda *args: "identity")
    monkeypatch.setattr(comparison, "generation_profile", lambda document: type("Profile", (), {"payload": document})())
    monkeypatch.setattr(comparison, "coverage_settings", lambda _: {"minimum_coverage_ratio": 0.5})
    received = []

    def execute(snapshot, *, hint_points, **kwargs):
        received.append((snapshot, hint_points))
        return {"status": "failed"}

    monkeypatch.setattr(comparison, "execute_generation", execute)
    experiment = comparison.prepare_experiment(saved, settings, {
        "counts": {name: 1 for name in MODES}, "seed": 41, "time_limit": 5,
        "workers": 2, "refinement_rounds": 0, "refinement_choice": "a",
    })
    for index, mode in enumerate(MODES):
        comparison.run_one(experiment, mode, index)
    assert [entry[0]["random_seed"] for entry in received] == [41, 42, 43, 44]
    for mode, (snapshot, hints) in zip(MODES, received):
        expected_hints, expected_zoning = MODES[mode]
        assert bool(hints) is expected_hints
        assert any(c["key"] == "geometry" for c in snapshot["configuration"]["floor_plan_solver"]["initial"]["hard_constraints"])
        assert any(c["key"] == "room_zoning" for c in snapshot["configuration"]["floor_plan_solver"]["initial"]["hard_constraints"]) is expected_zoning
        assert snapshot["initial_time_limit"] == 5
        assert snapshot["maximum_attempts"] == 1


def test_comparison_survives_page_context_and_retains_runs(monkeypatch, tmp_path):
    from fpg_lab.experiments.t_series.t03a import storage as run_store

    monkeypatch.setattr(run_store, "ROOT", tmp_path)
    storage = {}
    experiment = {"options": {"counts": {"Baseline": 2}}, "runs": [],
                  "evaluation": {"id": "evaluation"}, "configuration": {}, "settings": {}, "system": {}}
    monkeypatch.setattr(comparison, "run_one", lambda experiment, mode, index, cancel:
                        {"mode": mode, "index": index + 1, "seed": index, "duration": 0,
                         "outcome": {"status": "completed", "floor_plan": {"rooms": []}}})

    async def execute():
        await comparison.execute_experiment("test-tab", storage, experiment)

    asyncio.run(execute())
    assert storage["t03a_comparison"]["status"] == "completed"
    assert [row["index"] for row in storage["t03a_comparison"]["runs"]] == [1, 2]
    previous = run_store.latest_comparison("evaluation")
    assert run_store.read_case(previous["run_id"], 1)["outcome"]["floor_plan"] == {"rooms": []}
    assert "test-tab" not in comparison.JOBS
