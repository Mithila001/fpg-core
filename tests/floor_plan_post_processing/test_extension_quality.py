from dataclasses import replace

from shapely.geometry import box
from shapely.ops import unary_union

from fpg_core.domain import RoomType
from fpg_core.floor_plan_post_processing.config import WallExtensionConfig, WallExtensionRule
from fpg_core.floor_plan_post_processing.processors.extension_quality import extension_quality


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
