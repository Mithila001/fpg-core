from __future__ import annotations

import pytest
from types import SimpleNamespace

from fpg_core.domain import (
    BuildableSpaceRequestData,
    CandidateMap,
    CandidatePoint,
    FloorPlan,
    FloorPlanRoom,
    LandSide,
    Point,
    Polygon,
    RoadAttachment,
    RoadRole,
    RoadType,
    RoomId,
    RoomType,
    ResolvedCandidateGrid,
    SetbackCalculationMode,
    SetbackProfile,
    UsableLandConstraints,
    ValidationLimits,
)
from fpg_core.exceptions import ExecutionError
from fpg_core.exceptions import InvalidConfigurationError, InvalidInputError
from fpg_core.floor_plan_preprocessing.exceptions import (
    BusinessRuleError,
    ContextValidationError,
    ReferenceDataError,
)
from fpg_core.floor_plan_solver.exceptions import UnknownConstraintError
from fpg_core.floor_plan_solver.exceptions import InvalidSolverModelError
from fpg_core.floor_plan_solver.runner import _map_status
from ortools.sat.python import cp_model
from fpg_core.floor_plan_post_processing import (
    FloorPlanPostProcessingConfig,
    FloorPlanProcessor,
    PlaceholderRemovalConfig,
    PostProcessingRequest,
    ProcessorOutcome,
    ProcessorRegistry,
    ProcessorStatus,
    ProcessorUse,
    post_process_floor_plan,
)
from fpg_core.floor_plan_ventilation import (
    PhysicalMetricsConfig,
    PressureSolverConfig,
    VentilationConfig,
    analyze_natural_ventilation,
    prepare_airflow_network,
)
from fpg_core.buildable_land import BuildableLandConfig, BuildableLandRequest, BuildableLandStatus, calculate_buildable_land
from fpg_core.usable_land import UsableLandConfig, UsableLandRequest, UsableLandStatus, find_usable_land
from fpg_core.floor_plan_openings import (
    DEFAULT_OPENING_CONFIG,
    OpeningGenerationRequest,
    OpeningInputError,
    generate_openings,
)
from fpg_core.candidate_circulation.exceptions import CirculationPathNotFoundError
from fpg_core.candidate_circulation.pipeline import refine_candidate_circulation
from fpg_core.geometry_analysis import WallAnalysisConfig


def _plan() -> FloorPlan:
    boundary = Polygon((Point(0, 0), Point(40, 0), Point(40, 30), Point(0, 30)))
    room = FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", boundary)
    return FloorPlan(boundary, [room])


def test_post_processing_returns_independent_floor_plan():
    source = _plan()
    config = FloorPlanPostProcessingConfig("empty", ())

    execution = post_process_floor_plan(PostProcessingRequest(source), config=config)

    assert execution.result.floor_plan is not source
    assert execution.result.floor_plan.rooms[0] is not source.rooms[0]
    execution.result.floor_plan.rooms[0].name = "Edited result"
    assert source.rooms[0].name == "Living"


def test_post_processing_rolls_back_then_propagates_unexpected_error():
    class BrokenProcessor(FloorPlanProcessor):
        processor_id = "broken"
        description = "Mutates working state, then fails"
        config_type = PlaceholderRemovalConfig

        def __init__(self):
            self.working_plan = None

        def process(self, floor_plan, context, config):
            self.working_plan = floor_plan
            floor_plan.rooms[0].name = "temporary"
            raise ValueError("processor defect")

    source = _plan()
    processor = BrokenProcessor()
    config = FloorPlanPostProcessingConfig(
        "failure",
        (ProcessorUse("broken", PlaceholderRemovalConfig(), required=True),),
    )

    with pytest.raises(ExecutionError, match="processor defect"):
        post_process_floor_plan(
            PostProcessingRequest(source),
            config=config,
            registry=ProcessorRegistry([processor]),
        )

    assert source.rooms[0].name == "Living"
    assert processor.working_plan.rooms[0].name == "Living"
    assert processor.working_plan is not source


def test_ventilation_preparation_and_analysis_use_execution_envelopes():
    source = _plan()
    ventilation = VentilationConfig()
    wall_analysis = WallAnalysisConfig()

    prepared = prepare_airflow_network(source, ventilation, wall_analysis, include_details=True)
    analysis = analyze_natural_ventilation(
        source,
        ventilation,
        PressureSolverConfig(),
        PhysicalMetricsConfig(),
        wall_analysis,
    )

    assert prepared.details is None
    assert prepared.metadata.include_details is True
    assert prepared.result.nodes
    assert analysis.details is None
    assert analysis.metadata.include_details is False
    assert analysis.result.prepared_network is not None


def test_shared_exception_categories_match_the_failure_kind():
    assert isinstance(UnknownConstraintError(), InvalidConfigurationError)
    assert not isinstance(UnknownConstraintError(), ExecutionError)
    assert isinstance(BusinessRuleError("invalid room request"), InvalidInputError)
    assert isinstance(ReferenceDataError("missing room profile"), InvalidConfigurationError)
    assert isinstance(ContextValidationError("invalid prepared context"), ExecutionError)


def test_invalid_solver_model_is_an_execution_failure():
    with pytest.raises(InvalidSolverModelError):
        _map_status(cp_model.MODEL_INVALID)


def test_opening_generation_raises_for_invalid_input():
    source = _plan()
    source.rooms.append(source.rooms[0])

    with pytest.raises(OpeningInputError, match="room IDs must be unique"):
        generate_openings(
            OpeningGenerationRequest(source), config=DEFAULT_OPENING_CONFIG
        )


def test_land_searches_report_expected_unsuccessful_outcomes():
    boundary = Polygon((Point(0, 0), Point(100, 0), Point(100, 100), Point(0, 100)))
    request = BuildableSpaceRequestData(
        boundary,
        (RoadAttachment(0, RoadRole.MAIN_ENTRY, RoadType.MAIN_ROAD),),
    )

    def build_config(setback):
        profile = SetbackProfile(
            "test",
            "active",
            "test",
            SetbackCalculationMode.BASE_PLUS_ROAD_ADJUSTMENT,
            {side: setback for side in LandSide},
            {road: {side: 0 for side in LandSide} for road in RoadType},
        )
        return BuildableLandConfig(profile, ValidationLimits(4, 20, 10_000))

    impossible = calculate_buildable_land(
        BuildableLandRequest(request), config=build_config(100)
    )
    assert impossible.result.status is BuildableLandStatus.NO_BUILDABLE_LAND
    assert impossible.result.buildable_land is None
    assert impossible.result.outcome_message

    buildable = calculate_buildable_land(
        BuildableLandRequest(request), config=build_config(5)
    ).result
    unusable = find_usable_land(
        UsableLandRequest(
            buildable.buildable_land,
            buildable.normalized_land,
        ),
        config=UsableLandConfig(1000, 1000, 1, 200),
    )
    assert unusable.result.status is UsableLandStatus.NO_USABLE_LAND
    assert unusable.result.usable_land is None
    assert unusable.result.outcome_message


def test_candidate_circulation_reports_missing_route_as_expected_outcome(monkeypatch):
    candidate = CandidateMap(
        ResolvedCandidateGrid((0, 1, 2), (0, 1, 2)),
        (CandidatePoint(RoomId("living"), 1, 1, RoomType.LIVING_ROOM),),
    )
    validated = SimpleNamespace(source=SimpleNamespace(candidate=candidate))
    monkeypatch.setattr(
        "fpg_core.candidate_circulation.pipeline.validate_circulation_input",
        lambda *_: validated,
    )

    def missing_route(_):
        raise CirculationPathNotFoundError("No route satisfies a configured rule.")

    monkeypatch.setattr(
        "fpg_core.candidate_circulation.pipeline.run_routing_passes", missing_route
    )

    execution = refine_candidate_circulation(None, config=object())

    assert execution.result.candidate is candidate
    assert execution.result.status.value == "no_feasible_circulation"
    assert execution.result.outcome_message == "No route satisfies a configured rule."
