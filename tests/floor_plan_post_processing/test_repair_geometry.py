from shapely.geometry import Polygon, box

from fpg_core.floor_plan_post_processing.config import WallExtensionConfig
from fpg_core.floor_plan_post_processing.processors.wall_extension import (
    _patches,
    _problems,
    _remaining_defect_area,
    _round_robin,
)


def test_problem_detection_finds_pockets_recesses_and_exterior_steps() -> None:
    footprint = box(0, 0, 20, 20).difference(box(8, 8, 12, 12))
    pockets, recesses, steps = _problems(footprint, WallExtensionConfig(), 1e-6)
    assert len(pockets) == 1
    assert pockets[0].area == 16

    stepped = Polygon(((0, 0), (20, 0), (20, 20), (12, 20), (12, 14), (0, 14)))
    _, _, steps = _problems(stepped, WallExtensionConfig(), 1e-6)
    assert not steps  # A single normal L-shaped offset is not a defect.

    recessed = Polygon(
        ((0, 0), (20, 0), (20, 20), (14, 20), (14, 8), (6, 8), (6, 20), (0, 20))
    )
    _, recesses, _ = _problems(recessed, WallExtensionConfig(), 1e-6)
    assert recesses


def test_candidate_patches_stay_inside_target_and_obey_grid() -> None:
    room = box(0, 0, 10, 10)
    target = box(0, 10, 10, 20)
    patches = list(_patches(room, target, 10, 5, 1, 1e-6))
    assert patches
    assert all(target.covers(patch) for patch in patches)
    assert all(all(value.is_integer() for value in patch.bounds) for patch in patches)


def test_hallway_patches_sample_corridor_width_and_widening_caps():
    room = box(0, 0, 60, 10)
    target = box(0, 10, 60, 60)
    patches = list(_patches(room, target, 50, 10, 1, 1e-6,
                            hallway_width=10, hallway_widening_width=40,
                            hallway_widening_depth=10))
    dimensions = [(p.bounds[2] - p.bounds[0], p.bounds[3] - p.bounds[1])
                  for p in patches]
    assert (10, 50) in dimensions
    assert (40, 10) in dimensions
    assert all((width == 10 and depth <= 50) or
               (10 < width <= 40 and depth <= 10)
               for width, depth in dimensions)


def test_normal_exterior_bay_and_spaced_steps_are_not_repair_targets():
    config = WallExtensionConfig()
    bay = box(0, 0, 80, 100).difference(box(70, 30, 80, 70))
    assert not any(_problems(bay, config, 1e-6))
    staircase = Polygon(((0, 0), (40, 0), (40, 20), (50, 20),
                         (50, 40), (60, 40), (60, 60), (70, 60),
                         (70, 80), (0, 80)))
    assert not any(_problems(staircase, config, 1e-6))


def test_only_short_local_shelf_is_targeted():
    config = WallExtensionConfig()
    stair = Polygon(((0, 0), (40, 0), (40, 30), (43, 30),
                     (43, 35), (60, 35), (60, 70), (0, 70)))
    pockets, recesses, steps = _problems(stair, config, 1e-6)
    assert not pockets and not recesses
    assert steps
    assert all(p.area <= 85 for p in steps)
    assert any(p.equals(box(43, 30, 60, 35)) for p in steps)


def test_target_resolution_requires_no_remaining_defect_not_full_area_fill():
    target = box(0, 0, 20, 10)
    assert _remaining_defect_area(target, ([], [], [])) == 0
    assert _remaining_defect_area(target, ([], [box(10, 0, 20, 10)], [])) == 100
    # A remaining defect in a different category is not a complete repair.
    assert _remaining_defect_area(target, ([], [], [box(10, 0, 20, 10)])) == 100


def test_fair_search_rotates_and_reuses_unused_slots():
    from itertools import islice

    sources = (iter(["a1", "a2", "a3"]), iter(["b1"]), iter(["c1", "c2"]))
    assert list(islice(_round_robin(sources), 4)) == ["a1", "b1", "c1", "a2"]
    sources = (iter(["a1", "a2", "a3"]), iter(["b1"]), iter(["c1", "c2"]))
    assert list(_round_robin(sources)) == ["a1", "b1", "c1", "a2", "c2", "a3"]
