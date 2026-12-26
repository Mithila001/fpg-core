from math import isfinite

from ..domain import RoomType


def calculate_coverage(spec, settings):
    halls = sum(room.room_type is RoomType.HALLWAY for room in spec.rooms)
    floor_area = spec.floor.width * spec.floor.length
    room_maximum = sum(room.size.max_area for room in spec.rooms if room.room_type is not RoomType.HALLWAY)
    ratio = settings["minimum_coverage_ratio"]
    if type(ratio) not in (int, float) or not isfinite(ratio) or not 0 <= ratio <= 1:
        raise ValueError("Minimum coverage ratio must be between 0 and 1")
    return {
        "floor_area": floor_area,
        "non_hallway_maximum_area": room_maximum,
        "hallway_count": halls,
        "minimum_ratio": ratio,
        "is_estimate": False,
    }
