from types import SimpleNamespace

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from fpg_core.domain import RoomType, RoomWidthAxis
from fpg_core.floor_plan_post_processing.config import (
    WallExtensionConfig,
    WallExtensionRule,
)
from fpg_core.floor_plan_post_processing.processors.extension_quality import (
    _original_geometry,
)
from fpg_core.floor_plan_post_processing.processors.wall_extension import (
    _analyze_footprint,
    _contact_walls,
    _directional_patches,
    _local_target_state,
    _pocket_remains_required,
    _rectangular_sections,
    _repair_rejection,
)

TOL = 1e-6


def patches(room, target, room_type, distance, *, config=None, headroom=10000):
    config = config or WallExtensionConfig()
    rule = WallExtensionRule(room_type, distance, .9)
    spec = SimpleNamespace(size=SimpleNamespace(max_width=200, width_axis=RoomWidthAxis.ANY))
    walls = _original_geometry(room)[2]
    contacts = list(_contact_walls(room, walls, target, distance, TOL))
    return [p for contact in contacts for p in _directional_patches(
        contact, room, room, target, spec, rule, {"area_headroom": headroom},
        config, 1, TOL)]


def test_problem_detection_finds_pockets_recesses_and_exterior_steps():
    footprint = box(0, 0, 20, 20).difference(box(8, 8, 12, 12))
    pockets, recesses, steps = _analyze_footprint(footprint, WallExtensionConfig(), TOL).required
    assert len(pockets) == 1 and pockets[0].area == 16
    assert not recesses and not steps

    stepped = Polygon(((0, 0), (20, 0), (20, 20), (12, 20), (12, 14), (0, 14)))
    assert not any(_analyze_footprint(stepped, WallExtensionConfig(), TOL).required)
    recessed = box(0, 0, 20, 20).difference(box(6, 8, 14, 20))
    assert _analyze_footprint(recessed, WallExtensionConfig(), TOL).required[1]


def test_shallow_bay_is_discovered_but_optional():
    config = WallExtensionConfig(max_recess_ratio=0, required_recess_ratio=.75)
    bay = box(70, 30, 80, 70)
    analysis = _analyze_footprint(box(0, 0, 80, 100).difference(bay), config, TOL)
    assert not any(analysis.required)
    assert unary_union(analysis.optional).equals(bay)
    assert not config.repair_optional_recesses


def test_normal_staircase_is_not_a_required_defect():
    staircase = Polygon(((0, 0), (40, 0), (40, 20), (50, 20), (50, 40),
                         (60, 40), (60, 60), (70, 60), (70, 80), (0, 80)))
    assert not any(_analyze_footprint(staircase, WallExtensionConfig(), TOL).required)


def test_only_short_local_shelf_is_targeted():
    stair = Polygon(((0, 0), (40, 0), (40, 30), (43, 30),
                     (43, 35), (60, 35), (60, 70), (0, 70)))
    pockets, recesses, steps = _analyze_footprint(stair, WallExtensionConfig(), TOL).required
    assert not pockets and not recesses and steps
    assert all(p.area <= 85 for p in steps)
    assert any(p.equals(box(43, 30, 60, 35)) for p in steps)


def test_directional_patch_uses_exact_target_and_area_bound():
    room = box(0, 0, 22, 20)
    target = box(0, 20, 22, 36)
    result = patches(room, target, RoomType.LIVING_ROOM, 20)
    assert result[0].equals(target)
    assert len(result) <= 2
    assert all(target.covers(p) and all(v.is_integer() for v in p.bounds) for p in result)
    limited = patches(room, target, RoomType.LIVING_ROOM, 20, headroom=110)
    assert limited[0].equals(box(0, 20, 22, 25))


def test_fwa_uses_original_wall_not_contact_segment():
    room = box(0, 0, 20, 20)
    original_walls = _original_geometry(room)[2]
    full = list(_contact_walls(room, original_walls, box(0, 20, 20, 30), 20, TOL))
    partial = list(_contact_walls(room, original_walls, box(5, 20, 15, 30), 20, TOL))
    assert len(full) == len(partial) == 1
    assert full[0].full(TOL) and not partial[0].full(TOL)
    shifted = box(0, 0, 20, 24)
    contact = list(_contact_walls(shifted, original_walls, box(0, 24, 20, 30), 20, TOL))[0]
    assert contact.full(TOL) and contact.advance == 4


def test_hallway_directional_patches_preserve_corridor_and_widening_caps():
    room = box(0, 0, 60, 10)
    target = box(0, 10, 60, 60)
    result = patches(room, target, RoomType.HALLWAY, 50)
    dimensions = [(p.bounds[2]-p.bounds[0], p.bounds[3]-p.bounds[1]) for p in result]
    assert (10, 50) in dimensions and (40, 10) in dimensions
    assert all((w == 10 and d <= 50) or (10 < w <= 40 and d <= 10) for w, d in dimensions)
    assert len(result) <= 8


def test_complex_pocket_partition_covers_exact_area_without_overlap():
    gap = unary_union([box(10, 10, 25, 27), box(25, 26, 45, 27)])
    rectangles = _rectangular_sections(gap, TOL)
    assert len(rectangles) == 2
    assert all(p.equals(box(*p.bounds)) for p in rectangles)
    assert unary_union(rectangles).equals(gap)
    assert sum(p.area for p in rectangles) == gap.area


def test_required_arm_repair_can_leave_an_optional_entrance():
    config = WallExtensionConfig()
    bay = box(0, 20, 15, 37)
    arm = box(15, 36, 45, 37)
    footprint = box(0, 0, 60, 60).difference(unary_union([bay, arm]))
    before = _analyze_footprint(footprint, config, TOL)
    assert unary_union(before.required[1]).equals(arm)
    after = _analyze_footprint(footprint.union(arm), config, TOL)
    assert not any(after.required)
    assert unary_union(after.optional).equals(bay)
    assert _repair_rejection(before, after, arm, 1, TOL) is None
    assert _repair_rejection(before, before, arm, 1, TOL) is not None
    for room in (box(15, 37, 45, 60), box(15, 20, 45, 36)):
        assert any(p.equals(arm) for p in patches(room, arm, RoomType.BEDROOM, 5))


def test_optional_improvement_cannot_create_required_defect():
    config = WallExtensionConfig(required_recess_ratio=.75)
    outer = box(0, 0, 40, 40)
    bay = box(10, 30, 30, 40)
    before = _analyze_footprint(outer.difference(bay), config, TOL)
    # Filling the middle leaves two deep narrow recesses.
    after = _analyze_footprint(outer.difference(bay).union(box(14, 30, 26, 40)), config, TOL)
    assert not any(before.required) and any(after.required)
    assert _repair_rejection(before, after, bay, 3, TOL) is not None


def test_footprint_analysis_detects_recesses_only_once(monkeypatch):
    from importlib import import_module

    wall = import_module("fpg_core.floor_plan_post_processing.processors.wall_extension")
    detect = wall.detect_recesses
    calls = []

    def counted(*args, **kwargs):
        calls.append(args[0])
        return detect(*args, **kwargs)

    monkeypatch.setattr(wall, "detect_recesses", counted)
    analysis = wall._analyze_footprint(
        box(0, 0, 60, 60).difference(box(20, 30, 40, 60)), WallExtensionConfig(), TOL)
    assert analysis.severity[0] > 0
    assert len(calls) == 1


def test_local_failure_state_tracks_contact_rooms_and_their_neighbors():
    target = box(10, 0, 20, 10)
    shapes = {
        "contact": box(0, 0, 10, 10),
        "neighbor": box(0, 10, 10, 20),
        "far": box(100, 100, 110, 110),
    }
    before = _local_target_state(target, shapes, TOL)
    # A distant expansion does not alter local feasibility.
    assert _local_target_state(target, dict(shapes, far=box(100, 100, 115, 110)), TOL) == before
    # An expansion away from the target can still consume room capacity.
    assert _local_target_state(target, dict(shapes, contact=box(-5, 0, 10, 10)), TOL) != before
    # A neighbor's geometry can alter shared-wall protection.
    assert _local_target_state(target, dict(shapes, neighbor=box(0, 10, 15, 20)), TOL) != before
    # A previously unrelated room that reaches the target must invalidate.
    assert _local_target_state(target, dict(shapes, far=box(20, 0, 30, 10)), TOL) != before


def test_early_pocket_check_uses_connected_empty_components():
    config = WallExtensionConfig(min_pocket_area=3)
    target = box(0, 0, 10, 2)
    assert _pocket_remains_required(target, [box(0, 0, 8, 2)], config, TOL)
    # A split into two sub-threshold holes can be a valid repair.
    assert not _pocket_remains_required(target, [box(1, 0, 9, 2)], config, TOL)
    assert not _pocket_remains_required(target, [target], config, TOL)
    # At the threshold leave the decision to the exact full analysis.
    assert not _pocket_remains_required(target, [box(0, 0, 8.5, 2)], config, TOL)
