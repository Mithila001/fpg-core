from __future__ import annotations

from dataclasses import dataclass

import pytest

from fpg_core.domain import FloorPlan
from fpg_core.floor_plan_post_processing import (
    FloorPlanPostProcessingConfig,
    FloorPlanProcessor,
    PipelineStatus,
    PostProcessingContext,
    PostProcessingDetails,
    PostProcessingRequest,
    ProcessorError,
    ProcessorOutcome,
    ProcessorRegistry,
    ProcessorStatus,
    ProcessorUse,
    ValidationError,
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
        raise ProcessorError("expected failure")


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


def _profile(*, required_failure: bool = False) -> FloorPlanPostProcessingConfig:
    return FloorPlanPostProcessingConfig(
        name="test",
        processors=(
            ProcessorUse("optional_failure", _Config(), required=required_failure),
            ProcessorUse("dependent", _Config()),
            ProcessorUse("not_applicable", _Config()),
        ),
    )


def test_production_and_debug_execution(floor_plan: FloorPlan) -> None:
    production = post_process_floor_plan(
        PostProcessingRequest(floor_plan),
        config=_profile(),
        registry=_registry(),
    )
    assert production.result.status is PipelineStatus.SUCCESS
    assert production.details is None
    assert "must_roll_back" not in floor_plan.applied_transformations

    explicit_production = post_process_floor_plan(
        PostProcessingRequest(floor_plan),
        config=_profile(),
        registry=_registry(),
        include_details=False,
    )
    assert explicit_production.result.status is PipelineStatus.SUCCESS
    assert explicit_production.details is None

    debug = post_process_floor_plan(
        PostProcessingRequest(floor_plan),
        config=_profile(),
        registry=_registry(),
        include_details=True,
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
        PostProcessingRequest(floor_plan),
        config=_profile(required_failure=True),
        registry=_registry(),
        include_details=True,
    )

    assert execution.result.status is PipelineStatus.FAILED
    assert execution.result.failure is not None
    assert "must_roll_back" not in floor_plan.applied_transformations
    assert execution.details is not None
    assert len(execution.details.executions) == 1


def test_invalid_mode_is_rejected(floor_plan: FloorPlan) -> None:
    with pytest.raises(ValidationError, match="include_details"):
        post_process_floor_plan(
            PostProcessingRequest(floor_plan),
            config=_profile(),
            registry=_registry(),
            include_details="debug",  # type: ignore[arg-type]
        )


def test_wall_extension_without_solver_profile_closes_bedroom_bathroom_gap():
    """A new physical wall contact need not be a new functional pairing."""
    from shapely.geometry import box
    from shapely.ops import unary_union

    from fpg_core.domain import (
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
    from fpg_core.floor_plan_post_processing import (
        WallExtensionConfig,
        WallExtensionRule,
    )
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
    config = FloorPlanPostProcessingConfig(
        "independent_repair",
        (ProcessorUse("wall_extension", WallExtensionConfig(rules=(
            WallExtensionRule(RoomType.BEDROOM, 10, 0.45),
            WallExtensionRule(RoomType.ATTACHED_BATHROOM, 5, 0.15),
        )), required=True, validate_after=True),),
    )
    execution = post_process_floor_plan(
        PostProcessingRequest(plan, spec), config=config, include_details=True
    )
    assert execution.result.status is PipelineStatus.SUCCESS
    assert execution.details.executions[0].status is ProcessorStatus.CHANGED
    after = {r.id: to_shapely(r.boundary) for r in execution.result.floor_plan.rooms}
    assert unary_union(list(after.values())).equals(box(0, 0, 40, 41))
    assert all(after[rid].covers(shape) for rid, shape in before.items())
    assert after[RoomId("bath")].boundary.intersection(
        after[RoomId("other_bedroom")].boundary).length >= 30


@pytest.mark.parametrize("right_width, expected_first", [(10, "right"), (15, "left")])
def test_directional_repair_prioritizes_full_wall_then_flexibility(right_width, expected_first):
    """A complete pocket can be filled by either side; FWA precedes FS."""
    from shapely.geometry import box

    from fpg_core.domain import (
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
    from fpg_core.floor_plan_post_processing import (
        WallExtensionConfig,
        WallExtensionRule,
    )
    from fpg_core.floor_plan_post_processing.geometry import to_shapely

    def rectangle(x0, y0, x1, y1):
        return Polygon(tuple(Point(x, y) for x, y in
                             ((x0, y0), (x1, y0), (x1, y1), (x0, y1))))

    # The 2 x 10 hole is between both sides. The right room is either
    # 10 units tall (FWA) or 15 units tall (partial contact).
    # Right has higher FS in both cases; left wins only when right is partial.
    left_type = RoomType.LIVING_ROOM
    right_type = RoomType.BEDROOM
    left_flex, right_flex = .1, .9
    rooms = [
        FloorPlanRoom(id=RoomId("left"), name="Left", room_type=left_type,
                      boundary=rectangle(0, 5, 10, 15)),
        FloorPlanRoom(id=RoomId("right"), name="Right", room_type=right_type,
                      boundary=rectangle(12, 5, 22, 5+right_width)),
        FloorPlanRoom(id=RoomId("bottom"), name="Bottom", room_type=RoomType.KITCHEN,
                      boundary=rectangle(0, 0, 22, 5)),
        FloorPlanRoom(id=RoomId("top"), name="Top", room_type=RoomType.KITCHEN,
                      boundary=rectangle(0, 15, 12 if right_width == 15 else 22, 20)),
    ]
    plan = FloorPlan(boundary=rectangle(0, 0, 22, 20), rooms=rooms)
    spec = FloorPlanGenerationSpec(FloorSpec(22, 20),
        tuple(RoomSpec(r.id, r.room_type, r.name, RoomSizeSpec(3, 30, 10, 400))
              for r in rooms), ())
    wall = WallExtensionConfig(rules=(
        WallExtensionRule(left_type, 5, left_flex),
        WallExtensionRule(right_type, 5, right_flex),
    ))
    profile = FloorPlanPostProcessingConfig("directional", (
        ProcessorUse("wall_extension", wall, required=True, validate_after=True),))
    execution = post_process_floor_plan(
        PostProcessingRequest(plan, spec), config=profile, include_details=True
    )
    assert execution.result.status is PipelineStatus.SUCCESS
    outcome = execution.details.executions[0].outcome
    assert outcome.status is ProcessorStatus.CHANGED
    assert outcome.metrics["remaining_required"] == 0
    assert outcome.metrics["footprint_evaluations"] == 2
    accepted = [d for d in outcome.diagnostics if d.kind == "accepted"]
    assert [str(d.room_id) for d in accepted] == [expected_first]
    assert to_shapely(
        execution.result.floor_plan.rooms[0 if expected_first == "left" else 1].boundary
    ).covers(
        box(10, 5, 12, 15))


def _run_directional_fixture(rectangles, rules, floor_size):
    from fpg_core.domain import (
        FloorPlanGenerationSpec,
        FloorPlanRoom,
        FloorSpec,
        Point,
        Polygon,
        RoomId,
        RoomSizeSpec,
        RoomSpec,
    )
    from fpg_core.floor_plan_post_processing import WallExtensionConfig

    def rectangle(x0, y0, x1, y1):
        return Polygon(tuple(Point(x, y) for x, y in
                             ((x0, y0), (x1, y0), (x1, y1), (x0, y1))))

    rooms = [FloorPlanRoom(id=RoomId(name), name=name, room_type=kind,
                           boundary=rectangle(*bounds))
             for name, kind, bounds in rectangles]
    plan = FloorPlan(boundary=rectangle(0, 0, *floor_size), rooms=rooms)
    spec = FloorPlanGenerationSpec(FloorSpec(*floor_size),
        tuple(RoomSpec(r.id, r.room_type, r.name, RoomSizeSpec(3, 100, 10, 4000))
              for r in rooms), ())
    profile = FloorPlanPostProcessingConfig("directional_retries", (
        ProcessorUse("wall_extension", WallExtensionConfig(rules=rules),
                     required=True, validate_after=True),))
    execution = post_process_floor_plan(
        PostProcessingRequest(plan, spec), config=profile, include_details=True
    )
    assert execution.result.status is PipelineStatus.SUCCESS
    return plan, execution.details.executions[0].outcome


def test_directional_repair_retries_next_starting_wall():
    from fpg_core.domain import RoomType
    from fpg_core.floor_plan_post_processing import WallExtensionRule

    k = RoomType.KITCHEN
    # Pocket x=10..30, y=5..21. Both candidate walls have FWA.
    # Higher-FS living room grows by 10, leaving only 6 units for
    # the 10-wide hallway. Starting with the hallway instead works.
    _, outcome = _run_directional_fixture([
        ("living", RoomType.LIVING_ROOM, (10, 21, 30, 51)),
        ("hall", RoomType.HALLWAY, (0, 5, 10, 15)),
        ("left_upper", k, (0, 15, 10, 51)),
        ("right", k, (30, 5, 40, 51)),
        ("bottom", k, (0, 0, 40, 5)),
    ], (WallExtensionRule(RoomType.LIVING_ROOM, 10, 1.0),
        WallExtensionRule(RoomType.HALLWAY, 50, .1)), (40, 51))
    assert outcome.status is ProcessorStatus.CHANGED
    assert outcome.metrics["remaining_required"] == 0
    assert outcome.metrics["transactions_attempted"] == 2
    assert outcome.metrics["transaction_retries"] == 1
    assert outcome.metrics["early_pocket_rejections"] == 1
    assert outcome.metrics["footprint_evaluations"] == 2
    accepted = [d for d in outcome.diagnostics if d.kind == "accepted"]
    assert [str(d.room_id) for d in accepted] == ["hall", "living"]
    assert all(d.metrics["attempt"] == 2 for d in accepted)


def test_unchanged_local_failure_is_skipped_after_distant_repair():
    from fpg_core.domain import RoomType
    from fpg_core.floor_plan_post_processing import WallExtensionRule

    k = RoomType.KITCHEN
    # The larger left pocket has no eligible room. The right pocket
    # can be filled by the living room; that does not change left contacts.
    _, outcome = _run_directional_fixture([
        ("left", k, (0, 0, 10, 30)),
        ("left_bottom", k, (10, 0, 20, 10)),
        ("left_top", k, (10, 20, 20, 30)),
        ("left_right", k, (20, 0, 30, 30)),
        ("separator", k, (30, 0, 40, 30)),
        ("living", RoomType.LIVING_ROOM, (40, 10, 60, 20)),
        ("right", k, (63, 10, 70, 20)),
        ("right_bottom", k, (40, 0, 70, 10)),
        ("right_top", k, (40, 20, 70, 30)),
    ], (WallExtensionRule(RoomType.LIVING_ROOM, 10, .9),), (70, 30))
    assert outcome.status is ProcessorStatus.CHANGED
    assert outcome.metrics["remaining_required"] == 1
    assert outcome.metrics["transactions_attempted"] == 1
    assert outcome.metrics["failed_targets_skipped"] == 1
    assert outcome.metrics["footprint_evaluations"] == 2
