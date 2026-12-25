"""Small pinned-geometry smoke tests for the P-03-A constraint extension."""
import pytest

from fpg_core.domain import FloorPlanGenerationSpec, FloorSpec, RoomId, RoomSizeSpec, RoomSpec, RoomType, RoomWidthAxis
from fpg_core.floor_plan_solver import (
    FloorPlanSolveRequest, FloorPlanSolverConfig, HardConstraintUse, PreparationConfig,
    RoomPlacementHint, SeedPolicy, SeedSource, SolverConfig, generate_floor_plan,
)
from experiments.p_series.p03a.sizing import SPECIAL_DIMENSIONS


@pytest.mark.parametrize("special", [
    {"garage_minimum_length": 0, "veranda_ratio": {"min_ratio": 1.2, "max_ratio": 3.5}},
    {"garage_minimum_length": 48, "veranda_ratio": {"min_ratio": 0.5, "max_ratio": 3.5}},
    {"garage_minimum_length": 48, "veranda_ratio": {"min_ratio": 1.2, "max_ratio": 3.5}, "side_exposure": 1},
])
def test_invalid_special_dimensions_rejected(special):
    from fpg_core.floor_plan_solver.exceptions import InvalidProfileError

    with pytest.raises(InvalidProfileError):
        HardConstraintUse("aspect_ratio", {SPECIAL_DIMENSIONS: special})


@pytest.mark.parametrize("kind,width,length,expected", [
    (RoomType.GARAGE, 30, 45, False),  # area and directional ratio pass; minimum length fails
    (RoomType.GARAGE, 30, 50, True),
    (RoomType.VERANDA, 30, 15, True),
    (RoomType.VERANDA, 15, 30, True),
    (RoomType.VERANDA, 20, 20, False),
])
def test_special_room_dimensions(kind, width, length, expected):
    size = (RoomSizeSpec(24, 33, 1152, 1600, RoomWidthAxis.X)
            if kind is RoomType.GARAGE else RoomSizeSpec(15, 22, 300, 500, RoomWidthAxis.ANY))
    room = RoomSpec(RoomId(kind.value), kind, kind.value, size)
    spec = FloorPlanGenerationSpec(FloorSpec(80, 80), (room,), ())
    profile = FloorPlanSolverConfig(
        name="special-room-smoke",
        hard_constraints=(HardConstraintUse("aspect_ratio", {
            "overrides": {RoomType.GARAGE: {"min_ratio": .45, "max_ratio": .7},
                          RoomType.VERANDA: {"min_ratio": 1.2, "max_ratio": 3.5}},
            SPECIAL_DIMENSIONS: {
                "garage_minimum_length": 48, "veranda_ratio": {"min_ratio": 1.2, "max_ratio": 3.5},
            },
        }),),
        soft_constraints=(),
        solver=SolverConfig(max_time_seconds=2, num_search_workers=1),
        preparation=PreparationConfig(coordinate_scale=1),
        seed=SeedPolicy(source=SeedSource.CANDIDATE_HINTS, require_source=True,
                        apply_hints=False, position_tolerance=0, size_tolerance=0),
    )
    hint = RoomPlacementHint(room.id, 0, 0, width, length)
    result = generate_floor_plan(FloorPlanSolveRequest(spec, (hint,)), config=profile).result
    assert result.solved is expected


@pytest.mark.parametrize("width,length,blocked,expected", [
    (15, 30, True, False), (15, 30, False, True), (30, 15, True, True),
])
def test_veranda_side_exposure(width, length, blocked, expected):
    veranda = RoomSpec(RoomId("veranda"), RoomType.VERANDA, "veranda",
                       RoomSizeSpec(15, 30, 300, 500, RoomWidthAxis.ANY))
    blocker_size = RoomSizeSpec(10, 30, 100, 1000, RoomWidthAxis.ANY)
    left = RoomSpec(RoomId("left"), RoomType.BEDROOM, "left", blocker_size)
    right = RoomSpec(RoomId("right"), RoomType.BEDROOM, "right", blocker_size)
    rooms = (veranda, left, right) if blocked else (veranda, left)
    spec = FloorPlanGenerationSpec(FloorSpec(100, 100), rooms, ())
    profile = FloorPlanSolverConfig(
        name="exposure", hard_constraints=(HardConstraintUse("aspect_ratio", {
            SPECIAL_DIMENSIONS: {"garage_minimum_length": 48,
                "veranda_ratio": {"min_ratio": 1.2, "max_ratio": 3.5}, "side_exposure": True},
        }),), soft_constraints=(), solver=SolverConfig(max_time_seconds=2, num_search_workers=1),
        preparation=PreparationConfig(coordinate_scale=1),
        seed=SeedPolicy(source=SeedSource.CANDIDATE_HINTS, require_source=True,
                        apply_hints=False, position_tolerance=0, size_tolerance=0),
    )
    hints = (RoomPlacementHint(veranda.id, 30, 0, width, length),
             RoomPlacementHint(left.id, 10, 0, 20, length))
    if blocked:
        hints += (RoomPlacementHint(right.id, 30 + width, 0, 20, length),)
    result = generate_floor_plan(FloorPlanSolveRequest(spec, hints), config=profile).result
    assert result.solved is expected



@pytest.mark.parametrize("contact,minimum,expected", [(10, None, True), (13, 14, False), (14, 14, True)])
def test_veranda_living_minimum_contact(contact, minimum, expected):
    from fpg_core.domain import ConstraintStrength, MatchPolicy, RoomRelationSpec

    size = RoomSizeSpec(10, 30, 100, 900, RoomWidthAxis.ANY)
    veranda = RoomSpec(RoomId("veranda"), RoomType.VERANDA, "Veranda", size)
    living = RoomSpec(RoomId("living"), RoomType.LIVING_ROOM, "Living", size)
    relation = RoomRelationSpec(veranda.id, (living.id,), MatchPolicy.OR, ConstraintStrength.HARD)
    spec = FloorPlanGenerationSpec(FloorSpec(80, 80), (veranda, living), (relation,))
    settings = {}
    if minimum is not None:
        settings["veranda_living_minimum_overlap"] = minimum
    profile = FloorPlanSolverConfig(
        name="veranda-contact", hard_constraints=(HardConstraintUse("room_relations", {"minimum_overlap": 10}),
                          HardConstraintUse("circulation_relationships", settings)),
        soft_constraints=(), solver=SolverConfig(max_time_seconds=2, num_search_workers=1),
        preparation=PreparationConfig(coordinate_scale=1),
        seed=SeedPolicy(source=SeedSource.CANDIDATE_HINTS, require_source=True,
                        apply_hints=False, position_tolerance=0, size_tolerance=0),
    )
    hints = (RoomPlacementHint(veranda.id, 0, 0, 20, 10),
             RoomPlacementHint(living.id, 20 - contact, 10, 30, 20))
    result = generate_floor_plan(FloorPlanSolveRequest(spec, hints), config=profile).result
    assert result.solved is expected


@pytest.mark.parametrize("dining_x,expected", [(50, True), (51, False)])
def test_circulation_relationship_limits_hallway_travel(dining_x, expected):
    size = RoomSizeSpec(10, 100, 100, 1000, RoomWidthAxis.ANY)
    kinds = (RoomType.LIVING_ROOM, RoomType.HALLWAY, RoomType.KITCHEN, RoomType.DINING_ROOM)
    rooms = tuple(RoomSpec(RoomId(kind.value), kind, kind.value, size) for kind in kinds)
    geometry = ((0, 0, 10, 10), (0, 10, 80, 10), (0, 20, 10, 10), (dining_x, 20, 10, 10))
    hints = tuple(RoomPlacementHint(room.id, *bounds) for room, bounds in zip(rooms, geometry))
    spec = FloorPlanGenerationSpec(FloorSpec(100, 40), rooms, ())
    profile = FloorPlanSolverConfig(
        name="circulation-distance",
        hard_constraints=(HardConstraintUse("circulation_relationships"),),
        soft_constraints=(),
        solver=SolverConfig(max_time_seconds=2, num_search_workers=1),
        preparation=PreparationConfig(coordinate_scale=1),
        seed=SeedPolicy(source=SeedSource.CANDIDATE_HINTS, require_source=True,
                        apply_hints=False, position_tolerance=0, size_tolerance=0),
    )
    assert generate_floor_plan(FloorPlanSolveRequest(spec, hints), config=profile).result.solved is expected
