from __future__ import annotations

from dataclasses import replace

import pytest

from fpg_core.domain import (
    ExecutionMode,
    FloorPlan,
    FloorPlanGenerationSpec,
    FloorPlanRoom,
    FloorSpec,
    Point,
    Polygon,
    RoomId,
    RoomSizeSpec,
    RoomSpec,
    RoomType,
)
from fpg_core.floor_plan_scoring import (
    DEFAULT_FLOOR_PLAN_SCORING_CONFIG,
    DEFAULT_VENTILATION_ROOM_RULES,
    FUNCTIONAL_GROUP,
    NATURAL_VENTILATION_KEY,
    EvaluatorRule,
    NaturalVentilationEvaluator,
    NaturalVentilationEvaluatorSettings,
    NaturalVentilationScoringConfig,
    VentilationEvaluationStatus,
    VentilationRoomRule,
    create_default_registry,
    score_natural_ventilation_analysis,
    validate_scoring_config,
)
from fpg_core.floor_plan_scoring.context import ScoringContextFactory
from fpg_core.floor_plan_scoring.evaluators import (
    natural_ventilation as ventilation_evaluator,
)
from fpg_core.floor_plan_scoring.exceptions import ScoringConfigurationError
from fpg_core.floor_plan_ventilation import (
    AggregateMetricStatus,
    AnalysisStatus,
    MetricAvailability,
    SourceAttributionSummary,
    WindDirection,
    analyze_natural_ventilation,
)


def rectangle(x1: int, y1: int, x2: int, y2: int) -> Polygon:
    return Polygon((Point(x1, y1), Point(x2, y1), Point(x2, y2), Point(x1, y2)))


@pytest.fixture(scope="module")
def physical_analysis():
    rooms = (
        FloorPlanRoom(RoomId("bed"), RoomType.BEDROOM, "Bedroom", rectangle(0, 0, 20, 20)),
        FloorPlanRoom(RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", rectangle(30, 0, 50, 20)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hall", rectangle(0, 30, 40, 40)),
        FloorPlanRoom(RoomId("garage"), RoomType.GARAGE, "Garage", rectangle(50, 30, 70, 50)),
    )
    plan = FloorPlan(rectangle(0, 0, 80, 60), list(rooms))
    return plan, analyze_natural_ventilation(plan)


def with_age_based_ach(analysis, ach_by_room):
    aggregate_rooms = []
    for room in analysis.rooms:
        values = ach_by_room.get(room.room_type, (0.0,) * len(WindDirection))
        directional = []
        for index, item in enumerate(room.directional_metrics):
            metric = replace(
                item.metrics,
                age_based_ach=values[index],
                mean_air_age_s=None if values[index] == 0 else 3600.0 / values[index],
                air_age_status=(
                    MetricAvailability.STAGNANT if values[index] == 0
                    else MetricAvailability.AVAILABLE
                ),
            )
            directional.append(replace(item, metrics=metric))
        aggregate_rooms.append(replace(room, directional_metrics=tuple(directional)))
    return replace(analysis, rooms=tuple(aggregate_rooms))


def test_directional_scores_cap_and_room_formula(physical_analysis):
    _, base = physical_analysis
    values = (0.0, 1.0, 2.0, 3.2, 4.0, 6.0, 4.0, 4.0)
    analysis = with_age_based_ach(base, {RoomType.BEDROOM: values})
    result = score_natural_ventilation_analysis(analysis)
    bedroom = next(room for room in result.rooms if room.room_id == RoomId("bed"))

    assert tuple(item.score for item in bedroom.directional_scores) == (0, 25, 50, 80, 100, 100, 100, 100)
    assert bedroom.weighted_mean_directional_score == pytest.approx(69.375)
    assert bedroom.worst_direction_score == 0
    assert bedroom.worst_direction is WindDirection.FRONT
    assert bedroom.reliability_score == pytest.approx(62.5)
    assert bedroom.score == pytest.approx(51.0)
    assert bedroom.complete


def test_custom_directional_weights_drive_reliability(physical_analysis):
    _, base = physical_analysis
    weights = tuple(
        (direction, 0.1 if index < 4 else 0.15)
        for index, direction in enumerate(WindDirection)
    )
    analysis = replace(
        with_age_based_ach(base, {RoomType.BEDROOM: (3.2, 3.2, 3.2, 3.2, 3.19, 3.19, 3.19, 3.19)}),
        directional_weights=weights,
        directions=tuple(
            replace(item, weight=dict(weights)[item.wind_direction]) for item in base.directions
        ),
    )
    bedroom = next(
        room for room in score_natural_ventilation_analysis(analysis).rooms
        if room.room_id == RoomId("bed")
    )
    assert bedroom.reliable_directions == tuple(WindDirection)[:4]
    assert bedroom.reliability_score == pytest.approx(40.0)


def test_floor_plan_weights_eligible_rooms_and_uses_weakest_room(physical_analysis):
    _, base = physical_analysis
    analysis = with_age_based_ach(base, {
        RoomType.BEDROOM: (4.0,) * 8,
        RoomType.KITCHEN: (0.0,) * 8,
    })
    result = score_natural_ventilation_analysis(analysis)

    assert result.status is VentilationEvaluationStatus.COMPLETED
    assert result.eligible_room_count == 2
    assert result.importance_weighted_room_mean == pytest.approx(100 * 1.5 / 2.7)
    assert result.weakest_room_id == RoomId("kitchen")
    assert result.weakest_room_score == 0
    assert result.overall_score == pytest.approx(100 * 1.5 / 2.7 * 0.75)
    assert next(room for room in result.rooms if room.room_type is RoomType.HALLWAY).score is None
    assert next(room for room in result.rooms if room.room_type is RoomType.GARAGE).eligible is False


def test_unavailable_age_metrics_make_evaluation_incomplete(physical_analysis):
    _, base = physical_analysis
    analysis = with_age_based_ach(base, {RoomType.BEDROOM: (4.0,) * 8})
    bedroom = next(room for room in analysis.rooms if room.room_id == RoomId("bed"))
    broken_metric = replace(
        bedroom.directional_metrics[0].metrics,
        age_based_ach=None,
        air_age_status=MetricAvailability.FAILED,
    )
    broken_direction = replace(bedroom.directional_metrics[0], metrics=broken_metric)
    analysis = replace(
        analysis,
        status=AnalysisStatus.INCOMPLETE,
        rooms=tuple(
            replace(room, directional_metrics=(broken_direction, *room.directional_metrics[1:]))
            if room.room_id == bedroom.room_id else room
            for room in analysis.rooms
        ),
    )
    result = score_natural_ventilation_analysis(analysis)
    evaluated_bedroom = next(room for room in result.rooms if room.room_id == RoomId("bed"))

    assert result.status is VentilationEvaluationStatus.INCOMPLETE
    assert result.overall_score is None
    assert evaluated_bedroom.directional_scores[0].score is None
    assert evaluated_bedroom.score is None
    assert evaluated_bedroom.unavailable_directions == (WindDirection.FRONT,)


def test_upstream_source_attribution_is_reported_without_score_penalty(physical_analysis):
    _, base = physical_analysis
    analysis = with_age_based_ach(base, {
        RoomType.BEDROOM: (4.0,) * 8,
        RoomType.KITCHEN: (6.0,) * 8,
    })
    bedroom = next(room for room in analysis.rooms if room.room_id == RoomId("bed"))
    source = SourceAttributionSummary(
        RoomType.KITCHEN, 0.8, 0.8, WindDirection.FRONT, 1.0,
        AggregateMetricStatus.COMPLETE,
    )
    analysis_with_source = replace(
        analysis,
        rooms=tuple(
            replace(room, source_attribution=(source,)) if room.room_id == bedroom.room_id else room
            for room in analysis.rooms
        ),
    )
    baseline_score = score_natural_ventilation_analysis(analysis).overall_score
    result = score_natural_ventilation_analysis(analysis_with_source)

    assert result.overall_score == baseline_score
    assert any(item.code == "VENTILATION_UPSTREAM_SOURCE_ATTRIBUTION" for item in result.findings)


def test_evaluator_registers_without_default_activation_and_runs_once(physical_analysis, monkeypatch):
    plan, analysis = physical_analysis
    registry = create_default_registry()
    assert registry.contains(NATURAL_VENTILATION_KEY)
    assert all(rule.key != NATURAL_VENTILATION_KEY
               for rule in DEFAULT_FLOOR_PLAN_SCORING_CONFIG.evaluators)
    validate_scoring_config(replace(
        DEFAULT_FLOOR_PLAN_SCORING_CONFIG,
        evaluators=DEFAULT_FLOOR_PLAN_SCORING_CONFIG.evaluators + (
            EvaluatorRule(
                NATURAL_VENTILATION_KEY,
                FUNCTIONAL_GROUP,
                NaturalVentilationEvaluatorSettings(),
            ),
        ),
    ))
    calls = []

    def single_analysis(*args, **kwargs):
        calls.append((args, kwargs))
        return analysis

    monkeypatch.setattr(ventilation_evaluator, "analyze_natural_ventilation", single_analysis)
    evaluator = registry.get(NATURAL_VENTILATION_KEY)
    specification = FloorPlanGenerationSpec(
        FloorSpec(80, 60),
        tuple(RoomSpec(
            room.id, room.room_type, room.name, RoomSizeSpec(1, 100, 1, 10000)
        ) for room in plan.rooms),
        (),
    )
    context = ScoringContextFactory().build(plan, specification, mode=ExecutionMode.DEBUG)
    result = evaluator.evaluate(context, NaturalVentilationEvaluatorSettings())
    assert isinstance(evaluator, NaturalVentilationEvaluator)
    assert len(calls) == 1
    assert result.visualization_payload.analysis is analysis


def test_scoring_configuration_rejects_invalid_weights_and_targets():
    with pytest.raises(ScoringConfigurationError, match="sum to one"):
        NaturalVentilationScoringConfig(mean_directional_score_weight=0.7)
    with pytest.raises(ScoringConfigurationError, match="greater than zero"):
        VentilationRoomRule(RoomType.BEDROOM, True, 0, 1.0)
    assert NaturalVentilationScoringConfig().room_rules == DEFAULT_VENTILATION_ROOM_RULES


def test_no_eligible_room_is_not_applicable(physical_analysis):
    _, analysis = physical_analysis
    config = NaturalVentilationScoringConfig(
        room_rules=tuple(VentilationRoomRule(room_type, False) for room_type in RoomType)
    )
    result = score_natural_ventilation_analysis(analysis, config)
    assert result.status is VentilationEvaluationStatus.NOT_APPLICABLE
    assert result.overall_score is None
    assert result.eligible_room_count == 0
