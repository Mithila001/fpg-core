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
