from dataclasses import replace
from math import ceil
from unittest.mock import patch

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
    FloorPlanQuantitiesConfig,
    FloorPlanQuantityError,
    FloorPlanQuantityRequest,
    calculate_quantities,
    derive_physical_geometry,
    measure_architecture,
    measure_interior_wall_lengths,
    measure_interior_wall_surfaces,
)
from fpg_core.geometry_analysis import WallAnalysisConfig


def _derive_geometry(plan):
    return derive_physical_geometry(
        plan, DEFAULT_QUANTITIES_CONFIG, WallAnalysisConfig()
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

    result = _derive_geometry(plan)

    assert result.coordinate_scale == 10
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
    assert measurements.exterior_walls.gross_area_m2 > 28.0
    assert measurements.interior_walls.opening_deduction_m2 == 4.2
    partial = measure_interior_wall_surfaces(result, top_height_m=1)
    assert partial.opening_deduction_m2 == 2
    assert len(measurements.openings) == 1
    assert measurements.opening_counts[0].count == 1
    assert measure_interior_wall_lengths(result).opening_deduction_m == 2
    calculated = calculate_quantities(
        FloorPlanQuantityRequest(plan),
        config=DEFAULT_QUANTITIES_CONFIG,
        wall_analysis_config=WallAnalysisConfig(),
    ).result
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
    configured = calculate_quantities(
        FloorPlanQuantityRequest(plan),
        config=FloorPlanQuantitiesConfig(
                general_floor_tile_wastage=0.0,
                bathroom_floor_tile_wastage=0.15,
                bathroom_wall_tile_wastage=0.25,
            ),
        wall_analysis_config=WallAnalysisConfig(),
    ).result.materials
    assert configured.general_floor_tiles.wastage_fraction == 0.0
    assert configured.bathroom_floor_tiles.wastage_fraction == 0.15
    assert configured.bathroom_wall_tiles.wastage_fraction == 0.25


def test_exterior_faces_include_corner_extensions_once():
    room = FloorPlanRoom(
        RoomId("room"),
        RoomType.LIVING_ROOM,
        "Room",
        Polygon((Point(0, 0), Point(60, 0), Point(60, 40), Point(0, 40))),
    )
    plan = FloorPlan(boundary=room.boundary, rooms=[room], openings=[])

    geometry = _derive_geometry(plan)
    exterior = measure_architecture(plan, geometry, DEFAULT_QUANTITIES_CONFIG).exterior_walls

    assert sum(face.length_m for face in exterior.faces) == 20.6
    assert exterior.gross_area_m2 == 20.6 * DEFAULT_QUANTITIES_CONFIG.wall_height


def test_zero_sill_window_configuration_is_rejected():
    for name in ("window_sill_height", "bathroom_window_sill_height"):
        try:
            FloorPlanQuantitiesConfig(**{name: 0.0})
        except ValueError:
            pass
        else:
            raise AssertionError(f"{name}=0 should be rejected")


def test_window_on_physical_wall_ignores_default_generation_eligibility():
    room = FloorPlanRoom(
        RoomId("garage"),
        RoomType.GARAGE,
        "Garage",
        Polygon((Point(0, 0), Point(60, 0), Point(60, 40), Point(0, 40))),
    )
    window = FloorPlanOpening(
        OpeningId("window"),
        OpeningType.WINDOW,
        OpeningPurpose.DAYLIGHT,
        Point(20, 40),
        Point(40, 40),
        (room.id,),
    )
    plan = FloorPlan(boundary=room.boundary, rooms=[room], openings=[window])

    geometry = _derive_geometry(plan)

    assert len(geometry.openings) == 1
    assert geometry.openings[0].wall_id
    assert len(geometry.openings[0].face_ids) == 2


def test_opening_without_a_matching_physical_wall_is_rejected():
    room = FloorPlanRoom(
        RoomId("room"),
        RoomType.LIVING_ROOM,
        "Room",
        Polygon((Point(0, 0), Point(60, 0), Point(60, 40), Point(0, 40))),
    )
    window = FloorPlanOpening(
        OpeningId("window"),
        OpeningType.WINDOW,
        OpeningPurpose.DAYLIGHT,
        Point(20, 41),
        Point(40, 41),
        (room.id,),
    )
    plan = FloorPlan(boundary=room.boundary, rooms=[room], openings=[window])

    try:
        _derive_geometry(plan)
    except FloorPlanQuantityError as exc:
        assert "unmatched" in str(exc)
    else:
        raise AssertionError("an opening outside every physical wall should be rejected")


def test_window_on_shared_living_veranda_wall_is_measured():
    living = FloorPlanRoom(
        RoomId("living"), RoomType.LIVING_ROOM, "Living",
        Polygon((Point(0, 10), Point(30, 10), Point(30, 40), Point(0, 40))),
    )
    veranda = FloorPlanRoom(
        RoomId("veranda"), RoomType.VERANDA, "Veranda",
        Polygon((Point(0, 0), Point(30, 0), Point(30, 10), Point(0, 10))),
    )
    window = FloorPlanOpening(
        OpeningId("shared-window"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
        Point(10, 10), Point(18, 10), (living.id,),
    )
    plan = FloorPlan(
        boundary=Polygon((Point(0, 0), Point(30, 0), Point(30, 40), Point(0, 40))),
        rooms=[living, veranda], openings=[window],
    )

    geometry = _derive_geometry(plan)

    assert len(geometry.openings) == 1
    assert set(geometry.openings[0].face_ids) == {
        f"{geometry.openings[0].wall_id}:room:{living.id}",
        f"{geometry.openings[0].wall_id}:room:{veranda.id}",
    }


def test_window_with_unrelated_room_owner_is_rejected():
    room = FloorPlanRoom(
        RoomId("room"), RoomType.LIVING_ROOM, "Room",
        Polygon((Point(0, 0), Point(60, 0), Point(60, 40), Point(0, 40))),
    )
    window = FloorPlanOpening(
        OpeningId("window"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
        Point(20, 40), Point(40, 40), (RoomId("unrelated"),),
    )
    try:
        _derive_geometry(FloorPlan(room.boundary, [room], [window]))
    except FloorPlanQuantityError as exc:
        assert "unmatched" in str(exc)
    else:
        raise AssertionError("a window owner must belong to its analyzed wall")


def test_window_on_omitted_garage_front_wall_is_rejected():
    garage = FloorPlanRoom(
        RoomId("garage"), RoomType.GARAGE, "Garage",
        Polygon((Point(0, 0), Point(60, 0), Point(60, 40), Point(0, 40))),
    )
    window = FloorPlanOpening(
        OpeningId("front-window"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
        Point(20, 0), Point(40, 0), (garage.id,),
    )
    try:
        _derive_geometry(FloorPlan(garage.boundary, [garage], [window]))
    except FloorPlanQuantityError as exc:
        assert "excluded exterior wall" in str(exc)
    else:
        raise AssertionError("garage front wall openings are omitted from physical geometry")


def test_ambiguous_wall_association_is_rejected():
    from fpg_core.geometry_analysis import analyze_wall_topology

    room = FloorPlanRoom(
        RoomId("room"), RoomType.LIVING_ROOM, "Room",
        Polygon((Point(0, 0), Point(60, 0), Point(60, 40), Point(0, 40))),
    )
    window = FloorPlanOpening(
        OpeningId("window"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
        Point(20, 40), Point(40, 40), (room.id,),
    )
    plan = FloorPlan(room.boundary, [room], [window])
    prepared = analyze_wall_topology(plan, WallAnalysisConfig())
    wall = next(
        wall
        for wall in prepared.walls
        if wall.orientation.value == "horizontal" and wall.fixed_coordinate == 400
    )
    ambiguous = replace(prepared, walls=(*prepared.walls, wall))

    with patch(
        "fpg_core.floor_plan_quantities.geometry.analyze_wall_topology",
        return_value=ambiguous,
    ):
        try:
            _derive_geometry(plan)
        except FloorPlanQuantityError as exc:
            assert "ambiguous" in str(exc)
        else:
            raise AssertionError("multiple matching physical walls must be rejected")


def test_window_on_shared_enclosed_room_wall_is_measured():
    living = FloorPlanRoom(
        RoomId("living"), RoomType.LIVING_ROOM, "Living",
        Polygon((Point(0, 0), Point(30, 0), Point(30, 40), Point(0, 40))),
    )
    bedroom = FloorPlanRoom(
        RoomId("bedroom"), RoomType.BEDROOM, "Bedroom",
        Polygon((Point(30, 0), Point(60, 0), Point(60, 40), Point(30, 40))),
    )
    window = FloorPlanOpening(
        OpeningId("shared-window"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
        Point(30, 10), Point(30, 18), (living.id,),
    )
    plan = FloorPlan(
        boundary=Polygon((Point(0, 0), Point(60, 0), Point(60, 40), Point(0, 40))),
        rooms=[living, bedroom], openings=[window],
    )

    geometry = _derive_geometry(plan)

    assert len(geometry.openings) == 1
    assert set(geometry.openings[0].face_ids) == {
        f"{geometry.openings[0].wall_id}:room:{living.id}",
        f"{geometry.openings[0].wall_id}:room:{bedroom.id}",
    }
