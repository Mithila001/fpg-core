from dataclasses import replace

from fpg_core.domain import (
    FloorPlan,
    FloorPlanOpening,
    FloorPlanRoom,
    OpeningId,
    OpeningPurpose,
    OpeningType,
    Point,
    Polygon,
    RoomId,
    RoomType,
    WallOrientation,
)
from fpg_core.geometry_analysis import WallAnalysisConfig, analyze_wall_topology, matching_walls_for_opening


def _prepared():
    boundary = Polygon((Point(0, 0), Point(40, 0), Point(40, 30), Point(0, 30)))
    room = FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", boundary)
    return analyze_wall_topology(
        FloorPlan(boundary=boundary, rooms=[room], openings=[]), WallAnalysisConfig()
    )


def _opening(start, end):
    return FloorPlanOpening(
        OpeningId("opening"), OpeningType.DOOR, OpeningPurpose.ROOM_CONNECTION,
        Point(*start), Point(*end), (RoomId("living"),),
    )


def test_opening_match_tolerance_covers_small_offsets_but_not_wall_overshoot():
    prepared = _prepared()
    bottom_wall = next(
        wall for wall in prepared.walls
        if wall.orientation is WallOrientation.HORIZONTAL and wall.fixed_coordinate == 0
    )

    accepted = matching_walls_for_opening(
        _opening((-0.04, 0.03), (5, 0.03)), prepared, tolerance=0.05
    )
    rejected = matching_walls_for_opening(
        _opening((-0.06, 0.03), (5, 0.03)), prepared, tolerance=0.05
    )

    assert accepted == (bottom_wall,)
    assert rejected == ()


def test_zero_length_is_rejected_and_short_nonzero_opening_can_match():
    prepared = _prepared()
    bottom_wall = next(
        wall for wall in prepared.walls
        if wall.orientation is WallOrientation.HORIZONTAL and wall.fixed_coordinate == 0
    )

    assert matching_walls_for_opening(_opening((10, 0), (10, 0)), prepared) == ()
    assert matching_walls_for_opening(
        _opening((10, 0), (10.000001, 0)), prepared, tolerance=1e-7
    ) == (bottom_wall,)


def test_nearby_parallel_walls_remain_ambiguous_within_tolerance():
    prepared = _prepared()
    bottom_wall = next(
        wall for wall in prepared.walls
        if wall.orientation is WallOrientation.HORIZONTAL and wall.fixed_coordinate == 0
    )
    neighbor = replace(
        bottom_wall, id="nearby-wall", fixed_coordinate=bottom_wall.fixed_coordinate + 1
    )
    prepared = replace(prepared, walls=(bottom_wall, neighbor))

    matches = matching_walls_for_opening(
        _opening((10, 0.05), (20, 0.05)), prepared, tolerance=0.11
    )

    assert matches == (bottom_wall, neighbor)
