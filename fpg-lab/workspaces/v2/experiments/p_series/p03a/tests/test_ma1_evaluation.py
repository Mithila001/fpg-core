from experiments.p_series.p03a.configuration import default_profile
"""Profile and visualization contracts for the P03A evaluation workspace."""
from copy import deepcopy

from fpg_lab.foundation.configuration import read_config
from experiments.p_series.p03a.configuration import upgrade_profile
from experiments.p_series.p03a.evaluation_view import (
    EVALUATORS,
    COMPLIANCE,
    PLACEMENT,
    EXTERIOR,
    PRIVACY,
    TRAFFIC,
    evaluation_overlays,
    evaluation_rows,
    score_label,
)
from experiments.p_series.p03a.runtime import Runtime
from experiments.p_series.p03a.storage import ROOT, read_json


def test_default_profile_and_upgrade(tmp_path):
    default = default_profile()
    previous = deepcopy(default)
    previous["ma2"].pop("evaluation_version")
    previous["floor_plan_scoring"] = {}
    upgraded = upgrade_profile(previous, default)
    assert upgraded["floor_plan_scoring"] == default["floor_plan_scoring"]
    assert upgrade_profile(upgraded, default) == upgraded
    runtime = Runtime(tmp_path)
    try:
        profile = runtime.validate_profile(default)
        assert profile.payload["ma2"]["evaluation_version"] == 3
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


def test_evaluation_rows_use_essential_scores_without_details():
    case = {"scoring": {"result": {"evaluator_results": [
        {"evaluator_key": EXTERIOR, "status": "completed", "raw_score": 82.5,
         "passed_threshold": True, "contribution": 12.4},
    ]}}}
    rows = evaluation_rows(case)
    assert score_label(rows[EXTERIOR]) == "Pass"
    assert rows[EXTERIOR]["contribution"] == 12.4


def test_privacy_upgrade_preserves_existing_traffic_thresholds():
    default = default_profile()
    previous = deepcopy(default)
    previous["ma2"]["evaluation_version"] = 1
    rules = previous["floor_plan_scoring"]["evaluators"]
    rules[:] = [rule for rule in rules if rule["key"] not in (PRIVACY, COMPLIANCE, PLACEMENT)]
    traffic = next(rule for rule in rules if rule["key"] == TRAFFIC)
    traffic["weight"] = 25
    settings = traffic["settings"]
    settings.pop("complete_bedroom_routes")
    settings.pop("hallway_utilization_weight")
    settings.update(route_weight=70, interference_weight=30)
    route_rules = settings["routes"]["route_rules"]
    route_rules[:] = [rule for rule in route_rules if rule["rule_id"] != "bedroom_bedroom"]
    route_rules[0]["preferred_maximum_distance"] = 71
    upgraded = upgrade_profile(previous, default)
    assert upgraded["ma2"]["evaluation_version"] == 3
    by_key = {rule["key"]: rule for rule in upgraded["floor_plan_scoring"]["evaluators"]}
    assert by_key[TRAFFIC]["weight"] == 15
    assert by_key[PRIVACY]["weight"] == 10
    assert by_key[PLACEMENT]["weight"] == 15
    assert by_key[COMPLIANCE]["minimum_score"] == 100
    assert by_key[TRAFFIC]["settings"]["hallway_utilization_weight"] == 20
    assert by_key[TRAFFIC]["settings"]["routes"]["route_rules"][0]["preferred_maximum_distance"] == 71
    assert by_key[TRAFFIC]["settings"]["complete_bedroom_routes"]
    assert upgrade_profile(upgraded, default) == upgraded


def test_privacy_route_overlay():
    route = {"source_id": "a", "destination_id": "b", "distance": 30, "score": 70,
             "penalty": 30, "points": [[0, 0], [30, 0]],
             "intermediate_rooms": [{"room_name": "Living", "penalty": 30}]}
    overlay, = evaluation_overlays(PRIVACY, {"clearance": 3}, [route])
    assert overlay["color"] == "#f1cf76"
    assert "Living" in overlay["detail"]
    assert not evaluation_overlays(PRIVACY, {}, [route], "1")


def test_grouped_exposure_and_hallway_overlays():
    room = {"room_id": "bath", "name": "Bath", "actual": 15, "target": 0,
            "unit": "units", "passed": False, "score": 0,
            "ring": [[0, 0], [15, 0], [15, 20], [0, 20]],
            "segments": [{"side": "front", "length": 15, "points": [[0, 0], [15, 0]]}]}
    payload = {"checks": [{"id": "bathroom_front_exposure", "label": "No front exposure",
                            "passed": False, "rooms": [room]}]}
    overlays = evaluation_overlays(COMPLIANCE, payload, selected_check="bathroom_front_exposure")
    assert len(overlays) == 2 and all(o["color"] == "#f38ba8" for o in overlays)
    assert not evaluation_overlays(COMPLIANCE, payload, selected_check="other")
    halls = {"hallway_utilization": {"score": 0, "rooms": [
        {"name": "Hall", "area": 300, "ring": room["ring"], "used": False,
         "traffic_trip_count": 0, "privacy_trip_count": 0},
    ]}}
    overlay, = evaluation_overlays(TRAFFIC, halls, selected_check="hallway_utilization")
    assert overlay["color"] == "#f38ba8"
