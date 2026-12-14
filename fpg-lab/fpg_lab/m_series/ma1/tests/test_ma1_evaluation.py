"""Profile and visualization contracts for the MA1 evaluation workspace."""
from copy import deepcopy

from fpg_lab.m_series.ma1.configuration import upgrade_profile
from fpg_lab.m_series.ma1.evaluation_view import (
    EVALUATORS,
    EXTERIOR,
    TRAFFIC,
    evaluation_overlays,
    evaluation_rows,
    score_label,
)
from fpg_lab.m_series.ma1.runtime import Runtime
from fpg_lab.m_series.ma1.storage import ROOT, read_json


def test_default_profile_and_upgrade(tmp_path):
    default = read_json(ROOT / "configuration.default.json")
    previous = deepcopy(default)
    previous["ma1"].pop("evaluation_version")
    previous["floor_plan_scoring"] = {}
    upgraded = upgrade_profile(previous, default)
    assert upgraded["floor_plan_scoring"] == default["floor_plan_scoring"]
    assert upgrade_profile(upgraded, default) == upgraded
    runtime = Runtime(tmp_path)
    try:
        profile = runtime.validate_profile(default)
        assert profile.payload["ma1"]["evaluation_version"] == 1
        config = runtime.codec.decode_floor_scoring(profile.payload["floor_plan_scoring"])
        assert config.critical_gates_only
        assert {rule.key for rule in config.evaluators} == set(EVALUATORS)
        assert all(rule.enabled for rule in config.evaluators)
        assert sum(rule.weight for rule in config.evaluators if rule.group_key == "functional") == 100
    finally:
        runtime.close()


def test_overlay_modes_are_independent():
    payload = {"recesses": [{"rings": [[[0, 0], [10, 0], [10, 20], [0, 20]]],
                            "entrance": [[0, 0], [10, 0]], "width": 10,
                            "depth": 20, "ratio": 2, "severity": 1}]}
    assert len(evaluation_overlays(EXTERIOR, payload)) == 2
    assert not evaluation_overlays("geometry_integrity", payload)
    voids = {"voids": [{"points": [[0, 0], [1, 0], [1, 1]], "area": 1, "affects_score": True}]}
    assert evaluation_overlays("enclosed_voids", voids)[0]["label"] == "Void 1"
    routes = [
        {"source_id": "a", "destination_id": "b", "distance": 10, "score": 100,
         "points": [[0, 0], [10, 0]], "private_transit_ids": []},
        {"source_id": "b", "destination_id": "c", "distance": None, "score": 0, "points": []},
    ]
    assert len(evaluation_overlays(TRAFFIC, {"clearance": 3}, routes)) == 1
    assert not evaluation_overlays(TRAFFIC, {"clearance": 3}, routes, "1")


def test_independent_diagnostic_does_not_replace_official_validity():
    case = {
        "scoring": {"result": {"passed_critical": False}, "details": {"evaluator_results": [
            {"evaluator_key": "enclosed_voids", "status": "completed", "passed_threshold": False},
            {"evaluator_key": EXTERIOR, "status": "skipped"},
        ]}},
        "evaluation_diagnostics": [{"evaluator_key": EXTERIOR, "status": "completed",
                                    "evaluation": {"evaluator_key": EXTERIOR, "status": "completed",
                                                   "raw_score": 70, "contribution": 0}}],
    }
    rows = evaluation_rows(case)
    assert score_label(rows["enclosed_voids"]) == "Fail"
    assert rows[EXTERIOR]["diagnostic"]
    assert score_label(rows[EXTERIOR]) == "70.0"
    assert case["scoring"]["result"]["passed_critical"] is False
