"""Profile and visualization contracts for the P03A evaluation workspace."""
from copy import deepcopy
from types import SimpleNamespace
from typing import cast

import fpg_core.floor_plan_scoring.evaluators.natural_ventilation as ventilation
from experiments.p_series.p03a.configuration import default_profile, upgrade_profile
from experiments.p_series.p03a.evaluation_view import (
    COMPLIANCE,
    EVALUATORS,
    EXTERIOR,
    PLACEMENT,
    PRIVACY,
    TRAFFIC,
    evaluation_overlays,
    evaluation_rows,
    score_label,
    ventilation_room_scores,
)
from experiments.p_series.p03a.runtime import Runtime
from experiments.p_series.plan_view import ventilation_color
from fpg_core.domain import RoomType
from fpg_core.floor_plan_scoring.config import ScoringGroupRule
from fpg_core.floor_plan_scoring.context import ScoringContext
from fpg_core.floor_plan_scoring.evaluators import (
    InwardRecessEvaluator,
    InwardRecessSettings,
    NaturalVentilationEvaluator,
    NaturalVentilationEvaluatorSettings,
    inward_recess,
)
from fpg_core.floor_plan_scoring.evaluators.natural_ventilation import (
    NaturalVentilationEvaluation,
    VentilationEvaluationStatus,
)
from fpg_core.floor_plan_scoring.manager import FloorPlanScoreManager
from fpg_core.floor_plan_scoring.types import (
    FUNCTIONAL_GROUP,
    EvaluationStatus,
    EvaluatorExecutionResult,
    EvaluatorKey,
    FindingSeverity,
    GroupKey,
    ScoreFinding,
)
from shapely.geometry import LineString, box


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
        assert profile.payload["ma2"]["evaluation_version"] == 5
        config = runtime.codec.decode_floor_scoring(profile.payload["floor_plan_scoring"])
        assert config.critical_gates_only
        assert {rule.key for rule in config.evaluators} == set(EVALUATORS)
        assert all(rule.enabled for rule in config.evaluators)
        assert sum(rule.key == "natural_ventilation" for rule in config.evaluators) == 1
        functional_weights = {str(rule.key): rule.weight for rule in config.evaluators
                              if rule.group_key == "functional"}
        assert functional_weights == {
            "exterior_shape_quality": 17,
            "room_size_quality": 17,
            "architectural_room_relationship_quality": 8.5,
            "architectural_floor_traffic_quality": 12.75,
            "private_zone_quality": 8.5,
            "living_space_quality": 8.5,
            "room_placement_quality": 12.75,
            "natural_ventilation": 15,
        }
        ventilation_rule = next(rule for rule in config.evaluators
                                if rule.key == "natural_ventilation")
        assert isinstance(ventilation_rule.settings, NaturalVentilationEvaluatorSettings)
        customized = deepcopy(profile.payload["floor_plan_scoring"])
        custom_rule = next(item for item in customized["evaluators"]
                           if item["key"] == "natural_ventilation")
        custom_rule["settings"] = {"scoring_config": {"reliability_threshold": 0.75}}
        custom_config = runtime.codec.decode_floor_scoring(customized)
        custom_ventilation = next(rule for rule in custom_config.evaluators
                                  if rule.key == "natural_ventilation")
        assert custom_ventilation.settings.scoring_config.reliability_threshold == 0.75
        recess = next(rule for rule in config.evaluators if rule.key == "inward_recess")
        assert recess.group_key == "critical" and recess.minimum_score == 100
        assert recess.settings.minimum_width == 10
        assert sum(rule.weight for rule in config.evaluators if rule.group_key == "functional") == 100
    finally:
        runtime.close()


def test_ventilation_failure_scores_zero_and_keeps_its_weight(monkeypatch):
    def fail(*_args, **_kwargs):
        raise ArithmeticError("solver did not converge")

    monkeypatch.setattr(ventilation, "analyze_natural_ventilation", fail)
    context = cast(ScoringContext, SimpleNamespace(
        rooms=(SimpleNamespace(room_type=RoomType.BEDROOM),), floor_plan=None,
    ))
    result = NaturalVentilationEvaluator().evaluate(
        context, NaturalVentilationEvaluatorSettings()
    )
    assert result.status is EvaluationStatus.COMPLETED
    assert result.score == 0
    assert result.findings[0].code == "VENTILATION_COMPUTATION_FAILED"
    failed = EvaluatorExecutionResult(
        EvaluatorKey("natural_ventilation"), FUNCTIONAL_GROUP, result.status,
        result.score, 15, findings=result.findings,
    )
    successful = EvaluatorExecutionResult(
        EvaluatorKey("other_functional"), FUNCTIONAL_GROUP, EvaluationStatus.COMPLETED,
        100, 85,
    )
    weighted, _ = FloorPlanScoreManager._score_group(
        ScoringGroupRule(GroupKey("functional")), [failed, successful], 100,
        failed=False,
    )
    assert weighted[0].normalized_weight == 0.15
    assert weighted[0].contribution == 0


def test_ventilation_without_eligible_rooms_is_not_applicable(monkeypatch):
    def unexpected(*_args, **_kwargs):
        raise AssertionError("analysis should not run")

    monkeypatch.setattr(ventilation, "analyze_natural_ventilation", unexpected)
    context = cast(
        ScoringContext,
        SimpleNamespace(rooms=(SimpleNamespace(room_type=RoomType.HALLWAY),)),
    )
    result = NaturalVentilationEvaluator().evaluate(
        context, NaturalVentilationEvaluatorSettings()
    )
    assert result.status is EvaluationStatus.NOT_APPLICABLE
    assert result.score is None


def test_incomplete_ventilation_analysis_scores_zero_without_room_results(monkeypatch):
    settings = NaturalVentilationEvaluatorSettings()
    monkeypatch.setattr(
        ventilation, "analyze_natural_ventilation",
        lambda *_args, **_kwargs: SimpleNamespace(result=object()),
    )
    monkeypatch.setattr(
        ventilation, "score_natural_ventilation_analysis",
        lambda *_args, **_kwargs: NaturalVentilationEvaluation(
            VentilationEvaluationStatus.INCOMPLETE, None, None, None, None, 0, (),
            None, settings.scoring_config,
            (ScoreFinding("VENTILATION_INCOMPLETE", "A wind direction failed.", FindingSeverity.ERROR),),
        ),
    )
    context = cast(ScoringContext, SimpleNamespace(
        rooms=(SimpleNamespace(room_type=RoomType.BEDROOM),), floor_plan=None,
    ))
    result = NaturalVentilationEvaluator().evaluate(context, settings)
    assert result.status is EvaluationStatus.COMPLETED
    assert result.score == 0
    details = cast(NaturalVentilationEvaluation, result.visualization_payload)
    assert details.status is VentilationEvaluationStatus.INCOMPLETE
    assert details.rooms == ()


def test_ventilation_heatmap_uses_absolute_room_scores_and_hides_failures():
    payload = {
        "status": "completed",
        "rooms": [
            {"room_id": "bedroom_1", "eligible": True, "score": 0},
            {"room_id": "kitchen_1", "eligible": True, "score": 100},
            {"room_id": "hallway_1", "eligible": False, "score": None},
        ],
    }
    assert ventilation_room_scores(payload) == {"bedroom_1": 0, "kitchen_1": 100}
    assert ventilation_color(0) == "#e57373"
    assert ventilation_color(50) == "#f4d35e"
    assert ventilation_color(100) == "#68c48b"
    payload["status"] = "incomplete"
    assert ventilation_room_scores(payload) == {}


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


def test_inward_recess_overlays_distinguish_region_and_violating_section():
    ring = [[10, 10], [10, 40], [30, 40], [30, 10], [10, 10]]
    payload = {"recesses": [{
        "region": {"polygons": [[ring]], "width": 20, "depth": 30,
                   "depth_to_width_ratio": 1.5, "level": 1,
                   "violation_codes": ["INWARD_RECESS_DEPTH_TO_WIDTH_EXCEEDED"]},
        "entrance": [[10, 40], [30, 40]], "branch_count": 1,
        "sections": [{"polygons": [[ring]], "width": 5, "depth": 2,
                      "depth_to_width_ratio": .4, "level": 2,
                      "violation_codes": ["INWARD_RECESS_WIDTH_BELOW_MINIMUM"],
                      "entrances": [[[10, 40], [15, 40]]]}],
    }]}
    overlays = evaluation_overlays("inward_recess", payload)
    assert [overlay["color"] for overlay in overlays] == [
        "#f38ba8", "#f38ba8", "#f38ba8", "#f38ba8"
    ]
    assert overlays[0]["ring"] == ring
    assert overlays[1]["dashed"] and overlays[1]["closed"] is False
    assert "ratio exceeded" in overlays[0]["detail"]
    assert "width below minimum" in overlays[2]["detail"]
    assert "0.50 m" in overlays[2]["detail"]


def test_inward_recess_acceptance_and_empty_payload_overlays():
    ring = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]
    payload = {"recesses": [{
        "region": {"polygons": [[ring]], "width": 10, "depth": 5,
                   "depth_to_width_ratio": .5, "level": 1, "violation_codes": []},
        "entrance": [[0, 10], [10, 10]], "branch_count": 1, "sections": [],
    }]}
    overlays = evaluation_overlays("inward_recess", payload)
    assert len(overlays) == 2
    assert all(overlay["color"] == "#79d7a6" for overlay in overlays)
    assert evaluation_overlays("inward_recess", {}) == []


def test_inward_recess_rejected_result_keeps_visualization_details():
    payload = {"settings": {"minimum_width": 10, "max_depth_to_width_ratio": 1},
               "recesses": [{"region": {"width": 5}, "sections": []}]}
    case = {"scoring": {"result": {"evaluator_results": [{
        "evaluator_key": "inward_recess", "status": "completed", "raw_score": 0,
        "passed_threshold": False, "findings": [{"message": "width below minimum"}],
    }]}, "details": {"evaluator_results": [{
        "evaluator_key": "inward_recess", "metrics": [
            {"name": "recess_count", "value": 1},
            {"name": "violating_recess_count", "value": 1},
        ], "visualization_payload": payload,
    }]}}}
    row = evaluation_rows(case)["inward_recess"]
    assert score_label(row) == "Fail"
    assert row["visualization_payload"] == payload
    assert row["metrics"][1]["value"] == 1
    assert row["findings"][0]["message"] == "width below minimum"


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
    assert upgraded["ma2"]["evaluation_version"] == 5
    by_key = {rule["key"]: rule for rule in upgraded["floor_plan_scoring"]["evaluators"]}
    assert by_key[TRAFFIC]["weight"] == 12.75
    assert by_key[PRIVACY]["weight"] == 8.5
    assert by_key[PLACEMENT]["weight"] == 12.75
    assert by_key[COMPLIANCE]["minimum_score"] == 100
    assert by_key[TRAFFIC]["settings"]["hallway_utilization_weight"] == 20
    assert by_key[TRAFFIC]["settings"]["routes"]["route_rules"][0]["preferred_maximum_distance"] == 71
    assert by_key[TRAFFIC]["settings"]["complete_bedroom_routes"]
    assert upgrade_profile(upgraded, default) == upgraded


def test_version_three_upgrade_preserves_other_evaluators_and_enables_recess_policy():
    default = default_profile()
    previous = deepcopy(default)
    previous["ma2"]["evaluation_version"] = 3
    traffic = next(rule for rule in previous["floor_plan_scoring"]["evaluators"]
                   if rule["key"] == TRAFFIC)
    traffic["enabled"] = False
    traffic["settings"]["walking_clearance"] = 4
    previous["floor_plan_scoring"]["evaluators"] = [
        rule for rule in previous["floor_plan_scoring"]["evaluators"]
        if rule["key"] != "inward_recess"
    ]
    upgraded = upgrade_profile(previous, default)
    by_key = {rule["key"]: rule for rule in upgraded["floor_plan_scoring"]["evaluators"]}
    assert upgraded["ma2"]["evaluation_version"] == 5
    assert not by_key[TRAFFIC]["enabled"]
    assert by_key[TRAFFIC]["settings"]["walking_clearance"] == 4
    assert by_key["inward_recess"]["enabled"]
    assert by_key["inward_recess"]["settings"]["minimum_width"] == 10


def test_inward_recess_minimum_width_checks_overall_and_sections(monkeypatch):
    settings = InwardRecessSettings(minimum_width=10)
    section = SimpleNamespace(polygon=box(0, 0, 5, 2), width=5, depth=2, level=1,
                              parents=(), direction=(0, 1), entrance=None)
    recess = SimpleNamespace(polygon=box(0, 0, 12, 2), entrance=LineString(((0, 0), (12, 0))),
                             depth=2, sections=(section,), branch_count=1,
                             direction=(0, 1))
    monkeypatch.setattr(inward_recess, "detect_recesses", lambda *_args, **_kwargs: (recess,))
    context = SimpleNamespace(room_union=box(0, 0, 12, 4), include_details=False, rooms=())
    result = InwardRecessEvaluator().evaluate(cast(ScoringContext, context), settings)
    assert result.score == 0
    assert [finding.code for finding in result.findings] == ["INWARD_RECESS_WIDTH_BELOW_MINIMUM"]
    assert result.findings[0].metrics[1].value == 5


def test_inward_recess_width_and_ratio_policy_boundaries():
    from fpg_core.floor_plan_scoring.evaluators.inward_recess import _violations

    settings = InwardRecessSettings()
    assert _violations(4, 5, 1, settings) == ("INWARD_RECESS_WIDTH_BELOW_MINIMUM",)
    assert _violations(3, 9, 1, settings) == ("INWARD_RECESS_WIDTH_BELOW_MINIMUM",)
    assert _violations(3, 10, 1, settings) == ()
    assert _violations(10, 10, 1, settings) == ()
    assert _violations(11, 10, 1, settings) == ("INWARD_RECESS_DEPTH_TO_WIDTH_EXCEEDED",)
    assert _violations(3, 15, 1, settings) == ()
    assert _violations(20, 20, 1, settings) == ()
    assert _violations(25, 20, 1, settings) == ("INWARD_RECESS_DEPTH_TO_WIDTH_EXCEEDED",)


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
