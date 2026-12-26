from dataclasses import replace

from shapely.geometry import box
from shapely.ops import unary_union

from fpg_core.domain import RoomType
from fpg_core.floor_plan_post_processing.config import (
    WallExtensionConfig,
    WallExtensionRule,
)
from fpg_core.floor_plan_post_processing.processors.extension_quality import (
    expansion_flexibility,
    extension_quality,
)


def assess(original, patches, **changes):
    config = replace(WallExtensionConfig(), **changes)
    return extension_quality(original, unary_union([original, *patches]),
                             RoomType.LIVING_ROOM,
                             WallExtensionRule(RoomType.LIVING_ROOM, 10, 0.9),
                             config, 1e-6)


def test_shallow_and_deep_extensions():
    room = box(0, 0, 40, 40)
    assert assess(room, [box(10, 40, 25, 45)])[0] is None
    assert assess(room, [box(10, 40, 25, 49)])[0] == "deep central extension"
    assert assess(room, [box(0, 40, 5, 49)])[0] is not None


def test_cumulative_depth_and_distinct_extensions():
    room = box(0, 0, 40, 40)
    assert assess(room, [box(0, 40, 20, 45), box(0, 45, 20, 50)])[2]["extension_count"] == 1
    assert assess(room, [box(0, 40, 20, 45), box(0, 45, 20, 51)])[0] == "cumulative extension distance"
    assert assess(room, [box(0, 40, 40, 45), box(40, 0, 45, 40)])[2]["extension_count"] == 2
    assert assess(room, [box(0, 40, 40, 45), box(40, 0, 45, 40)], max_extensions_per_room=1)[0] == "extension count limit"


def test_separated_protrusions_on_same_wall():
    room = box(0, 0, 40, 40)
    assert assess(room, [box(0, 40, 10, 45), box(30, 40, 40, 45)])[0] == "separated extensions on one wall"


def test_small_shallow_normal_extension():
    room = box(0, 0, 40, 40)
    assert assess(room, [box(10, 40, 13, 42)])[0] is None
    assert assess(room, [box(10, 40, 13, 43)])[0] == "deep narrow extension"


def test_hallway_length_branch_and_widening_limits():
    room = box(0, 0, 60, 10)
    config = WallExtensionConfig()
    rule = next(r for r in config.rules if r.room_type is RoomType.HALLWAY)

    def check(patch):
        return extension_quality(room, room.union(patch), RoomType.HALLWAY,
                                 rule, config, 1e-6)[0]

    assert check(box(60, 0, 110, 10)) is None
    assert check(box(60, 0, 111, 10)) == "cumulative extension distance"
    assert check(box(20, 10, 30, 60)) is None
    assert check(box(10, 10, 50, 20)) is None
    assert check(box(10, 10, 51, 20)) == "hallway widening limit"
    assert check(box(10, 10, 50, 21)) == "hallway widening limit"
    assert check(box(20, 10, 25, 15)) is not None


def test_expansion_flexibility_distinguishes_small_repairs_from_room_preference():
    config = WallExtensionConfig()
    room = box(0, 0, 20, 20)
    info = {"score": 0.03, "area_headroom": 100}
    shallow = expansion_flexibility(room, box(0, 20, 20, 21), info, config, 1e-6)
    deep = expansion_flexibility(room, box(0, 20, 20, 25), info, config, 1e-6)
    assert shallow["micro_repair"]
    assert shallow["expansion_depth"] == 1
    assert shallow["attachment_width"] == 20
    assert shallow["expansion_flexibility"] > 0.7
    assert not deep["micro_repair"]
    assert deep["expansion_flexibility"] < 0.03
    # A thin rectangle extending from its short end is not a shallow repair.
    narrow = expansion_flexibility(room, box(20, 0, 30, 1), info, config, 1e-6)
    assert narrow["expansion_depth"] == 10
    assert not narrow["micro_repair"]


def test_shallow_addition_with_excessive_relative_area_is_not_micro():
    config = WallExtensionConfig()
    room = box(0, 0, 20, 10)
    result = expansion_flexibility(
        room, box(0, 10, 20, 12), {"score": 0.1, "area_headroom": 100}, config, 1e-6
    )
    assert result["relative_patch_area"] == 0.2
    assert not result["micro_repair"]


def test_original_room_measurements_can_be_reused_across_candidates(monkeypatch):
    from importlib import import_module

    module = import_module("fpg_core.floor_plan_post_processing.processors.extension_quality")
    original = box(0, 0, 40, 40)
    candidates = [
        original.union(box(0, 40, 20, 45)),
        original.union(box(0, 40, 20, 51)),
        unary_union([original, box(0, 40, 40, 45), box(40, 0, 45, 40)]),
    ]
    config = WallExtensionConfig()
    rule = WallExtensionRule(RoomType.LIVING_ROOM, 10, 0.9)
    expected = [extension_quality(original, c, RoomType.LIVING_ROOM, rule, config, 1e-6)
                for c in candidates]
    measure = module.measure_room_shape
    calls = []

    def counted(shape):
        calls.append(shape)
        return measure(shape)

    monkeypatch.setattr(module, "measure_room_shape", counted)
    prepared = module._original_geometry(original)
    actual = [extension_quality(original, c, RoomType.LIVING_ROOM, rule, config, 1e-6,
                                original_geometry=prepared)
              for c in candidates]
    assert actual == expected
    assert sum(shape.equals(original) for shape in calls) == 1
