from math import ceil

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
)
from fpg_core.floor_plan_quantities import (
    DEFAULT_QUANTITIES_CONFIG,
    FloorPlanQuantityRequest,
    calculate_quantities,
    derive_physical_geometry,
    measure_architecture,
    measure_interior_wall_lengths,
    measure_interior_wall_surfaces,
)


def test_centered_exterior_walls_and_net_room_geometry():
    boundary = Polygon((Point(0, 0), Point(60, 0), Point(60, 40), Point(0, 40)))
    living = FloorPlanRoom(
        RoomId("living"),
        RoomType.LIVING_ROOM,
        "Living",
        Polygon((Point(0, 0), Point(20, 0), Point(20, 30), Point(0, 30))),
    )
    bathroom = FloorPlanRoom(
        RoomId("bathroom"),
        RoomType.BATHROOM,
        "Bathroom",
        Polygon((Point(20, 0), Point(40, 0), Point(40, 30), Point(20, 30))),
    )
    garage = FloorPlanRoom(
        RoomId("garage"),
        RoomType.GARAGE,
        "Garage",
        Polygon((Point(40, 0), Point(60, 0), Point(60, 30), Point(40, 30))),
    )
    veranda = FloorPlanRoom(
        RoomId("veranda"),
        RoomType.VERANDA,
        "Veranda",
        Polygon((Point(0, 30), Point(60, 30), Point(60, 40), Point(0, 40))),
    )
    door = FloorPlanOpening(
        OpeningId("door"),
        OpeningType.DOOR,
        OpeningPurpose.ROOM_CONNECTION,
        Point(20, 10),
        Point(20, 20),
        (living.id, bathroom.id),
    )
    plan = FloorPlan(
        boundary=boundary,
        rooms=[living, bathroom, garage, veranda],
        openings=[door],
    )

    result = derive_physical_geometry(plan)

    assert result.walls
    assert result.wall_footprint.area > 0
    assert result.floor_level_wall_footprint.area < result.wall_footprint.area
    assert result.room_floor_geometry[living.id].area < 20 * 30
    assert result.room_floor_geometry[bathroom.id].area < 20 * 30
    assert result.building_footprint.area > 60 * 40
    assert set(result.openings[0].face_ids) == {
        f"{result.openings[0].wall_id}:room:{living.id}",
        f"{result.openings[0].wall_id}:room:{bathroom.id}",
    }
    measurements = measure_architecture(plan, result, DEFAULT_QUANTITIES_CONFIG)
    assert measurements.floor_areas.original_occupied_area_m2 == 24
    assert measurements.interior_walls.opening_deduction_m2 == 4.2
    partial = measure_interior_wall_surfaces(result, top_height_m=1)
    assert partial.opening_deduction_m2 == 2
    assert len(measurements.openings) == 1
    assert measurements.opening_counts[0].count == 1
    assert measure_interior_wall_lengths(result).opening_deduction_m == 2
    calculated = calculate_quantities(FloorPlanQuantityRequest(plan, DEFAULT_QUANTITIES_CONFIG))
    materials = calculated.materials
    by_room = {room.room_id: room.net_area_m2 for room in measurements.floor_areas.rooms}
    assert materials.general_floor_tiles.net_coverage_area_m2 == by_room[living.id]
    assert materials.bathroom_floor_tiles.net_coverage_area_m2 == by_room[bathroom.id]
    for tiles in (materials.general_floor_tiles, materials.bathroom_floor_tiles):
        assert tiles.net_coverage_area_m2 >= 0
        assert tiles.required_coverage_area_m2 == tiles.net_coverage_area_m2 * (
            1 + tiles.wastage_fraction
        )
        assert tiles.purchase_tile_count == ceil(
            tiles.required_coverage_area_m2 / tiles.individual_tile_area_m2
        )
    assert materials.bathroom_wall_tiles.opening_deduction_area_m2 > 0
    assert materials.skirting.net_required_length_m < materials.skirting.gross_eligible_length_m
    assert materials.skirting.purchase_length_m == (materials.skirting.net_required_length_m * 1.1)
    assert calculated.measurements.paintable_walls.interior_net_area_m2 == (
        calculated.measurements.interior_walls.net_area_m2
        - materials.bathroom_wall_tiles.net_coverage_area_m2
    )
