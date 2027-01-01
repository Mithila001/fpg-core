from pathlib import Path

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from infrastructure.evaluation.policy import load_policy_file
from infrastructure.evaluation.spatial_analysis.openings import minimum_wall_end_clearance
from infrastructure.evaluation.spatial_analysis.recesses import analyze_recesses
from infrastructure.evaluation.spatial_analysis.geometry import qualifying_rectangle
from infrastructure.evaluation.spatial_analysis.footprint import analyze_footprint
from infrastructure.evaluation.spatial_analysis.opening_geometry import analyze_openings
from infrastructure.evaluation.spatial_analysis.navigation import inside_path, portal_route, portal_route_alternatives
from infrastructure.evaluation.spatial_analysis.rooms import analyze_rooms
from infrastructure.evaluation.spatial_analysis.exposure import analyze_exposure


ROOT = Path(__file__).resolve().parents[1]


def test_offset_opening_uses_actual_clearance_to_continuous_wall_run_ends():
    wall = Polygon([(0, 0), (30, 0), (30, 10), (0, 10)])
    opening = LineString([(0.5, 0), (8.5, 0)])
    clearance, owners = minimum_wall_end_clearance(opening, (("room", wall),))
    assert clearance == 0.5
    assert owners[0]["end_clearance"] == 21.5


def test_collinear_boundary_vertices_do_not_limit_opening_end_clearance():
    wall = Polygon([(0, 0), (10, 0), (30, 0), (30, 10), (0, 10)])
    opening = LineString([(12, 0), (20, 0)])
    clearance, owners = minimum_wall_end_clearance(opening, (("room", wall),))
    assert clearance == 10
    assert owners[0]["start_clearance"] == 12
    assert owners[0]["end_clearance"] == 10


def test_shared_wall_clearance_uses_each_owners_actual_wall_extent():
    left = box(0, 0, 30, 10)
    right = box(2, -10, 28, 0)
    opening = LineString([(5, 0), (10, 0)])
    clearance, owners = minimum_wall_end_clearance(opening, (("left", left), ("right", right)))
    assert clearance == 3
    assert {item["room_id"]: item["start_clearance"] for item in owners} == {"left": 5, "right": 3}


def test_recess_analysis_exposes_sections_and_enforces_nesting_policy():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    footprint = box(0, 0, 100, 100).difference(unary_union((box(20, 0, 80, 20), box(30, 20, 70, 40))))
    result = analyze_recesses(footprint, policy)
    assert result.status == "fail"
    pocket = result.measurements["pockets"][0]
    assert pocket["mouth_width"] == 60
    assert pocket["depth"] == 40
    assert len(pocket["sections"]) == 2
    assert pocket["sections"][1]["width"] == 40
    assert any(item.code == "RECESS_NESTING_LIMIT_EXCEEDED" for item in result.findings)


def test_asymmetric_usable_dimensions_allow_configured_orientation():
    witness, complete = qualifying_rectangle(box(0, 0, 25, 18), 18, 25, allow_rotation=True)
    assert complete
    assert witness is not None


def test_ordinary_corner_offset_is_not_reported_as_an_inward_recess():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    footprint = Polygon([(0, 0), (40, 0), (40, 10), (20, 10), (20, 30), (0, 30)])
    assert analyze_recesses(footprint, policy).status == "not_applicable"


def test_recess_sections_retain_perpendicular_and_branched_structure():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    outer = box(0, 0, 100, 100)
    perpendicular = outer.difference(unary_union((box(40, 0, 60, 30), box(30, 20, 70, 40))))
    branch = outer.difference(unary_union((box(40, 0, 60, 20), box(20, 20, 80, 40), box(35, 40, 65, 60))))
    perpendicular_result = analyze_recesses(perpendicular, policy)
    branch_result = analyze_recesses(branch, policy)
    assert any(section["direction"][0] for section in perpendicular_result.measurements["pockets"][0]["sections"])
    assert len(branch_result.measurements["pockets"][0]["sections"]) > 2
    assert max(section["level"] for section in branch_result.measurements["pockets"][0]["sections"]) > 1


def test_footprint_analysis_separates_union_from_shared_room_boundaries():
    rooms = {
        "left": box(0, 0, 10, 10),
        "right": box(10, 0, 20, 10),
    }
    measured = analyze_footprint(rooms, "south")
    assert measured.occupied_area == 200
    assert measured.perimeter == 60
    assert measured.shared_boundaries == (("left", "right", 10.0),)
    assert measured.exterior_boundary.length == 60
    assert measured.shared_boundary_geometry[0][2]
    assert measured.frontmost == 0
    assert measured.rearmost == 10


def test_opening_analysis_keeps_owner_side_endpoint_clearance_and_portal_status():
    from infrastructure.evaluation.domain import Candidate, Opening, OpeningKind, OpeningRole, Point2, Polygon2, Room, RoomType

    left = Room("left", RoomType.LIVING_ROOM, Polygon2(tuple(Point2(x, y) for x, y in ((0, 0), (30, 0), (30, 10), (0, 10)))))
    right = Room("right", RoomType.KITCHEN, Polygon2(tuple(Point2(x, y) for x, y in ((0, -10), (30, -10), (30, 0), (0, 0)))))
    opening = Opening("shared", OpeningKind.PASSAGE, OpeningRole.CONNECTION,
                      (Point2("0.5", 0), Point2("8.5", 0)), ("left", "right"))
    from shapely.geometry import Polygon as Shape
    shapes = {room.id: Shape([(float(p.x), float(p.y)) for p in room.polygon.vertices]) for room in (left, right)}
    measured = analyze_openings(Candidate((left, right), (opening,)), shapes, {"shared"}, {"shared"}).by_id()["shared"]
    assert measured.minimum_end_clearance == 0.5
    assert measured.pedestrian_portal_eligible
    assert measured.wall_association == "shared"


def test_opening_analysis_distinguishes_total_wall_from_longest_remaining_segment():
    from infrastructure.evaluation.domain import Candidate, Opening, OpeningKind, OpeningRole, Point2, Polygon2, Room, RoomType

    room = Room("living", RoomType.LIVING_ROOM, Polygon2(tuple(Point2(x, y) for x, y in ((0, 0), (50, 0), (50, 10), (0, 10)))))
    first = Opening("first", OpeningKind.DOOR, OpeningRole.SECONDARY_ENTRANCE,
                    (Point2(10, 0), Point2(20, 0)), ("living",))
    second = Opening("second", OpeningKind.DOOR, OpeningRole.SECONDARY_ENTRANCE,
                     (Point2(30, 0), Point2(40, 0)), ("living",))
    measured = analyze_openings(Candidate((room,), (first, second)), {"living": box(0, 0, 50, 10)}, {"first", "second"})
    first_geometry = measured.by_id()["first"]
    owner = first_geometry.owner_wall_measurements[0]
    assert owner["total_remaining_wall_length"] == 30
    assert owner["left_remaining_segment"] == 10
    assert owner["right_remaining_segment"] == 30
    assert owner["longest_remaining_contiguous_segment"] == 10
    assert first_geometry.remaining_contiguous_length == 10


def test_portal_route_does_not_force_intermediate_room_representative_point():
    navigation = {
        "safe_regions": {"a": (box(-20, 40, 0, 60),), "b": (box(0, 0, 100, 100),), "c": (box(10, 40, 30, 60),)},
        "portal_centers": {
            ("ab", ("a", 0), ("b", 0)): ((0, 50), (0, 50)),
            ("bc", ("b", 0), ("c", 0)): ((10, 50), (10, 50)),
            ("bc_alt", ("b", 0), ("c", 0)): ((10, 50), (10, 50)),
        },
    }
    route = portal_route("a", "c", navigation)
    assert route is not None
    assert route[0] == 30
    assert route[1] == ("a", "b", "c")
    assert route[4][0] == (-10.0, 50.0)
    assert route[4][-1] == (20.0, 50.0)
    assert len(portal_route_alternatives("a", "c", navigation)) == 2


def test_clearance_region_route_witness_stays_inside_concave_walkable_geometry():
    region = Polygon([(0, 0), (20, 0), (20, 5), (5, 5), (5, 20), (0, 20)])
    route = inside_path(region, Point(2, 15), Point(15, 2))
    assert route is not None and len(route) > 2
    assert all(region.buffer(1e-8).covers(LineString((left, right))) for left, right in zip(route, route[1:]))


def test_room_analysis_reuses_usable_union_and_keeps_narrow_residual_witness():
    from shapely.ops import unary_union

    shape = unary_union((box(0, 0, 30, 30), box(30, 0, 35, 60)))
    room = analyze_rooms({"room": shape})["room"]
    usable = room.usable_regions(20, 20)
    assert usable.complete
    assert usable.coverage < 1
    assert usable.residual.area > 0
    assert room.usable_regions(20, 20) is usable


def test_exposure_analysis_measures_direction_and_trusted_site_setback():
    shape = box(10, 5, 30, 25)
    footprint = shape
    buildable = box(0, 0, 40, 40)
    measured = analyze_exposure({"room": shape}, footprint, "south", buildable)["room"]
    assert dict(measured.directional)["south"] == 20
    assert measured.front_setback == 0
    assert measured.site_front_setback == 5
