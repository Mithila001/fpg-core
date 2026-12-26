from fpg_core.domain import (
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
from fpg_core.floor_plan_post_processing import (
    FloorPlanPostProcessingConfig,
    PipelineStatus,
    PostProcessingRequest,
    ProcessorUse,
    VerandaExpansionConfig,
    post_process_floor_plan,
)
from fpg_core.floor_plan_post_processing.geometry import to_shapely


def test_veranda_expansion_both_axes_and_partial_obstruction():
    def rect(x1, y1, x2, y2):
        return Polygon(tuple(Point(x, y) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))))

    for vertical in (False, True):
        def shape(x1, y1, x2, y2, vertical=vertical):
            return rect(y1, x1, y2, x2) if vertical else rect(x1, y1, x2, y2)
        rooms = [
            FloorPlanRoom(id=RoomId("living"), name="Living", room_type=RoomType.LIVING_ROOM,
                          boundary=shape(0, 10, 30, 20)),
            FloorPlanRoom(id=RoomId("veranda"), name="Veranda", room_type=RoomType.VERANDA,
                          boundary=shape(10, 5, 20, 10)),
            FloorPlanRoom(id=RoomId("obstacle"), name="Bedroom", room_type=RoomType.BEDROOM,
                          boundary=shape(25, 5, 30, 10)),
        ]
        plan = FloorPlan(boundary=shape(0, 0, 40, 30), rooms=rooms)
        spec = FloorPlanGenerationSpec(FloorSpec(40, 40),
            tuple(RoomSpec(r.id, r.room_type, r.name, RoomSizeSpec(1, 100, 1, 2000)) for r in rooms), ())
        config = FloorPlanPostProcessingConfig("test", (ProcessorUse(
            "veranda_expansion", VerandaExpansionConfig(min_expansion_width=5),
            required=True, validate_after=True),))
        result = post_process_floor_plan(
            PostProcessingRequest(plan, spec), config=config
        )
        assert result.result.status is PipelineStatus.SUCCESS
        bounds = to_shapely(result.result.floor_plan.rooms[1].boundary).bounds
        assert abs(bounds[1 if vertical else 0]) < 1e-4
        assert abs(bounds[3 if vertical else 2] - 25) < 1e-4
        assert abs((bounds[2] - bounds[0] if vertical else bounds[3] - bounds[1]) - 5) < 1e-4


def test_grid_alignment_validation_rejects_fractional_room_vertex():
    import pytest

    from fpg_core.floor_plan_post_processing.exceptions import ValidationError
    from fpg_core.floor_plan_post_processing.validation import validate_grid_alignment

    def rect(x):
        return Polygon(tuple(Point(a, b) for a, b in ((0, 0), (x, 0), (x, 2), (0, 2))))

    room = FloorPlanRoom(id=RoomId("room"), name="Room", room_type=RoomType.LIVING_ROOM,
                         boundary=rect(1.5))
    plan = FloorPlan(boundary=rect(4), rooms=[room])
    with pytest.raises(ValidationError):
        validate_grid_alignment(plan, grid_size=1, tolerance=1e-6)
    validate_grid_alignment(plan, grid_size=0.5, tolerance=1e-6)


def test_expands_around_living_room_corner_until_obstacle():
    def rect(x1, y1, x2, y2):
        return Polygon(tuple(Point(x, y) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))))

    rooms = [
        FloorPlanRoom(id=RoomId("living"), name="Living", room_type=RoomType.LIVING_ROOM, boundary=rect(10, 10, 30, 30)),
        FloorPlanRoom(id=RoomId("veranda"), name="Veranda", room_type=RoomType.VERANDA, boundary=rect(0, 5, 30, 10)),
        FloorPlanRoom(id=RoomId("bedroom"), name="Bedroom", room_type=RoomType.BEDROOM, boundary=rect(0, 23, 10, 30)),
    ]
    plan = FloorPlan(boundary=rect(0, 0, 40, 40), rooms=rooms)
    spec = FloorPlanGenerationSpec(FloorSpec(40, 40), tuple(
        RoomSpec(r.id, r.room_type, r.name, RoomSizeSpec(1, 100, 1, 2000)) for r in rooms), ())
    config = FloorPlanPostProcessingConfig("test", (ProcessorUse(
        "veranda_expansion", VerandaExpansionConfig(), required=True, validate_after=True),))
    result = post_process_floor_plan(
        PostProcessingRequest(plan, spec), config=config
    )
    assert result.result.status is PipelineStatus.SUCCESS
    veranda = to_shapely(result.result.floor_plan.rooms[1].boundary)
    assert veranda.area == 280
    assert veranda.intersection(
        to_shapely(result.result.floor_plan.rooms[2].boundary)
    ).area == 0
