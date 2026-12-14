from shapely.geometry import Polygon, box

from fpg_core.geometry_analysis import (
    boundary_distance,
    detect_recesses,
    detect_voids,
    directional_exposure,
    exterior_profile,
    is_rectilinear,
    measure_room_shape,
    occupied_footprint,
    room_polygon,
    shared_boundary,
)


def test_room_measurements_and_contact_distinguish_wall_from_corner() -> None:
    first = room_polygon(((0, 0), (2, 0), (2, 2), (0, 2)))
    wall = room_polygon(((2, 0), (4, 0), (4, 2), (2, 2)))
    corner = room_polygon(((2, 2), (4, 2), (4, 4), (2, 4)))

    assert first.area == 4
    assert (first.centroid.x, first.centroid.y) == (1, 1)
    assert shared_boundary(first, wall).length == 2
    assert shared_boundary(first, corner).length == 0
    assert boundary_distance(first, wall) == 0
    assert boundary_distance(first, box(5, 0, 7, 2)) == 3


def test_footprint_void_and_rectilinearity() -> None:
    outer = Polygon(
        ((0, 0), (10, 0), (10, 10), (0, 10)),
        holes=[((2, 2), (2, 4), (4, 4), (4, 2))],
    )
    footprint = occupied_footprint((outer,))

    assert [void.area for void in detect_voids(footprint)] == [4]
    assert is_rectilinear(((0, 0), (2, 0), (2, 1), (0, 1)), 1e-6)
    assert not is_rectilinear(((0, 0), (2, 1), (0, 2)), 1e-6)


def test_recess_detection_can_include_section_entrances() -> None:
    footprint = Polygon(
        ((0, 0), (10, 0), (10, 10), (7, 10), (7, 4), (3, 4), (3, 10), (0, 10))
    )

    plain = detect_recesses(footprint, 1e-6)
    detailed = detect_recesses(footprint, 1e-6, include_section_entrances=True)

    assert len(plain) == len(detailed) == 1
    assert plain[0].depth == detailed[0].depth == 6
    assert detailed[0].sections
    assert all(section.entrance is not None for section in detailed[0].sections)


def test_exterior_profile_exposure_and_shape_measurements() -> None:
    footprint = Polygon(((0, 0), (10, 0), (10, 10), (6, 10), (6, 7), (0, 7)))
    profile = exterior_profile(footprint, "back")
    assert [
        (segment.start, segment.end, segment.position) for segment in profile.segments
    ] == [(0, 6, 7), (6, 10, 10)]
    assert [step.depth for step in profile.steps] == [3]

    room = box(0, 0, 10, 10)
    blocked = directional_exposure(room, {"blocker": box(0, 12, 10, 14)}, "back")
    clear = directional_exposure(room, {}, "back")
    assert blocked.full_exposure is False
    assert blocked.exposed_length == 0
    assert blocked.obstructing_room_ids == ("blocker",)
    assert clear.full_exposure is True
    assert clear.longest_exposed_segment == 10

    shape = measure_room_shape(footprint)
    assert (shape.width, shape.height, shape.concave_corners) == (10, 10, 1)


def test_opposite_exterior_profiles_share_probes_without_changing_profiles(monkeypatch):
    from shapely.geometry import GeometryCollection
    from shapely.geometry.base import BaseGeometry
    from shapely.ops import unary_union

    from fpg_core.geometry_analysis.exterior_profile import _exterior_profiles

    footprints = (
        Polygon(((0, 0), (10, 0), (10, 10), (6, 10), (6, 7), (0, 7))),
        box(0, 0, 20, 20).difference(box(8, 8, 12, 12)),
        unary_union([box(0, 0, 10, 10), box(12, 4, 16, 14)]),
        GeometryCollection(),
    )
    directions = ("back", "left", "front", "right")
    intersection = BaseGeometry.intersection
    calls = []

    def counted(self, other, *args, **kwargs):
        calls.append(self)
        return intersection(self, other, *args, **kwargs)

    monkeypatch.setattr(BaseGeometry, "intersection", counted)
    for footprint in footprints:
        calls.clear()
        separate = {d: exterior_profile(footprint, d) for d in directions}
        separate_count = sum(shape is footprint for shape in calls)
        calls.clear()
        combined = _exterior_profiles(footprint, directions)
        combined_count = sum(shape is footprint for shape in calls)
        assert combined == separate
        assert tuple(combined) == directions
        assert 2 * combined_count == separate_count
        if not footprint.is_empty:
            assert combined_count > 0
        # Step clustering uses object identity for adjacent wall segments.
        for profile in combined.values():
            assert all(any(step.before is s for s in profile.segments)
                       and any(step.after is s for s in profile.segments)
                       for step in profile.steps)
