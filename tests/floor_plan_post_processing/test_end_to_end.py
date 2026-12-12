from __future__ import annotations

from dataclasses import dataclass

import pytest

from fpg_core.domain import ExecutionMode, FloorPlan
from fpg_core.floor_plan_post_processing import (
    FloorPlanProcessor,
    PipelineStatus,
    PostProcessingContext,
    PostProcessingDetails,
    PostProcessingProfile,
    PostProcessingRequest,
    ProcessorOutcome,
    ProcessorRegistry,
    ProcessorStatus,
    ProcessorUse,
)
from fpg_core.floor_plan_post_processing.api import post_process_floor_plan


@dataclass(frozen=True)
class _Config:
    pass


class _OptionalFailure(FloorPlanProcessor):
    processor_id = "optional_failure"
    description = "test failure"
    config_type = _Config

    def process(
        self, floor_plan: FloorPlan, context: PostProcessingContext, config: object
    ) -> ProcessorOutcome:
        floor_plan.applied_transformations.add("must_roll_back")
        raise RuntimeError("expected failure")


class _Dependent(FloorPlanProcessor):
    processor_id = "dependent"
    description = "test dependency"
    config_type = _Config
    prerequisites = ("optional_failure",)

    def process(
        self, floor_plan: FloorPlan, context: PostProcessingContext, config: object
    ) -> ProcessorOutcome:
        raise AssertionError("a failed prerequisite must skip this processor")


class _NotApplicable(FloorPlanProcessor):
    processor_id = "not_applicable"
    description = "test applicability"
    config_type = _Config

    def is_applicable(
        self, floor_plan: FloorPlan, context: PostProcessingContext, config: object
    ) -> tuple[bool, str]:
        return False, "not needed"

    def process(
        self, floor_plan: FloorPlan, context: PostProcessingContext, config: object
    ) -> ProcessorOutcome:
        raise AssertionError("non-applicable processor must not run")


def _registry() -> ProcessorRegistry:
    return ProcessorRegistry((_OptionalFailure(), _Dependent(), _NotApplicable()))


def _profile(*, required_failure: bool = False) -> PostProcessingProfile:
    return PostProcessingProfile(
        name="test",
        processors=(
            ProcessorUse("optional_failure", _Config(), required=required_failure),
            ProcessorUse("dependent", _Config()),
            ProcessorUse("not_applicable", _Config()),
        ),
    )


def test_production_and_debug_execution(floor_plan: FloorPlan) -> None:
    production = post_process_floor_plan(
        PostProcessingRequest(floor_plan, _profile()),
        registry=_registry(),
    )
    assert production.result.status is PipelineStatus.SUCCESS
    assert production.details is None
    assert "must_roll_back" not in floor_plan.applied_transformations

    explicit_production = post_process_floor_plan(
        PostProcessingRequest(floor_plan, _profile()),
        registry=_registry(),
        mode=ExecutionMode.PRODUCTION,
    )
    assert explicit_production.result.status is PipelineStatus.SUCCESS
    assert explicit_production.details is None

    debug = post_process_floor_plan(
        PostProcessingRequest(floor_plan, _profile()),
        registry=_registry(),
        mode=ExecutionMode.DEBUG,
    )
    assert isinstance(debug.details, PostProcessingDetails)
    assert [item.status for item in debug.details.executions] == [
        ProcessorStatus.FAILED,
        ProcessorStatus.SKIPPED,
        ProcessorStatus.NOT_APPLICABLE,
    ]
    assert debug.details.executions[0].rolled_back


def test_required_failure_stops_after_rollback(floor_plan: FloorPlan) -> None:
    execution = post_process_floor_plan(
        PostProcessingRequest(floor_plan, _profile(required_failure=True)),
        registry=_registry(),
        mode=ExecutionMode.DEBUG,
    )

    assert execution.result.status is PipelineStatus.FAILED
    assert execution.result.failure is not None
    assert "must_roll_back" not in floor_plan.applied_transformations
    assert execution.details is not None
    assert len(execution.details.executions) == 1


def test_invalid_mode_is_rejected(floor_plan: FloorPlan) -> None:
    with pytest.raises(TypeError, match="ExecutionMode"):
        post_process_floor_plan(
            PostProcessingRequest(floor_plan, _profile()),
            registry=_registry(),
            mode="debug",  # type: ignore[arg-type]
        )


def test_wall_extension_without_solver_profile_closes_bedroom_bathroom_gap():
    """A new physical wall contact need not be a new functional pairing."""
    from shapely.geometry import box
    from shapely.ops import unary_union

    from fpg_core.domain import (
        FloorPlanGenerationSpec, FloorPlanRoom, FloorSpec, Point, Polygon,
        RoomId, RoomSizeSpec, RoomSpec, RoomType,
    )
    from fpg_core.floor_plan_post_processing import WallExtensionConfig, WallExtensionRule
    from fpg_core.floor_plan_post_processing.geometry import to_shapely

    def rectangle(x0, y0, x1, y1):
        return Polygon(tuple(Point(x, y) for x, y in
                             ((x0, y0), (x1, y0), (x1, y1), (x0, y1))))

    rooms = [
        FloorPlanRoom(id=RoomId("original_bedroom"), name="Bedroom 1",
                      room_type=RoomType.BEDROOM, boundary=rectangle(0, 0, 10, 41)),
        FloorPlanRoom(id=RoomId("bath"), name="Attached Bathroom",
                      room_type=RoomType.ATTACHED_BATHROOM, boundary=rectangle(10, 0, 40, 20)),
        FloorPlanRoom(id=RoomId("other_bedroom"), name="Bedroom 2",
                      room_type=RoomType.BEDROOM, boundary=rectangle(10, 21, 40, 41)),
    ]
    plan = FloorPlan(boundary=rectangle(0, 0, 40, 41), rooms=rooms)
    spec = FloorPlanGenerationSpec(
        FloorSpec(40, 41),
        tuple(RoomSpec(r.id, r.room_type, r.name, RoomSizeSpec(5, 40, 100, 1600))
              for r in rooms),
        (),
    )
    before = {r.id: to_shapely(r.boundary) for r in rooms}
    config = PostProcessingProfile(
        "independent_repair",
        (ProcessorUse("wall_extension", WallExtensionConfig(rules=(
            WallExtensionRule(RoomType.BEDROOM, 10, 0.45),
            WallExtensionRule(RoomType.ATTACHED_BATHROOM, 5, 0.15),
        )), required=True, validate_after=True),),
    )
    execution = post_process_floor_plan(
        PostProcessingRequest(plan, config, spec), mode=ExecutionMode.DEBUG
    )
    assert execution.result.status is PipelineStatus.SUCCESS
    assert execution.details.executions[0].status is ProcessorStatus.CHANGED
    after = {r.id: to_shapely(r.boundary) for r in plan.rooms}
    assert unary_union(list(after.values())).equals(box(0, 0, 40, 41))
    assert all(after[rid].covers(shape) for rid, shape in before.items())
    assert after[RoomId("bath")].boundary.intersection(
        after[RoomId("other_bedroom")].boundary).length >= 30
