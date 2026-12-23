"""T01A spatial descriptors, independent of candidate quality scoring."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from math import hypot

from fpg_core.domain import RoomType

from .config import DESCRIPTOR_NAMES, PRIVATE, PUBLIC


@dataclass(frozen=True)
class Measures:
    horizontal: float
    vertical: float
    hallway_count: int
    relative_applicable: bool
    garage_x: float | None = None
    veranda_x: float | None = None
    room_spread: float | None = None
    hallway_spread: float | None = None

    def archive_values(self) -> list[float]:
        # Hallway count distinguishes 0/1 retained halls. N/A spread uses bin zero.
        return [float(getattr(self, key) or 0.0) for key in DESCRIPTOR_NAMES]


def _centroid(points):
    return tuple(sum(values) / len(points) for values in zip(*points, strict=True))


def _spread(centers, diagonal):
    if len(centers) < 2:
        return None
    distance_sum = sum(hypot(a[0] - b[0], a[1] - b[1]) for a, b in combinations(centers, 2))
    return min(1.0, distance_sum / (len(centers) * (len(centers) - 1) / 2 * diagonal))


def measure(prepared, candidate) -> Measures:
    spec = prepared.generation_spec
    expected = {room.room_type for room in spec.rooms}
    applicable = bool(expected & PUBLIC) and bool(expected & PRIVATE)
    rooms = defaultdict(list)
    for point in candidate.points:
        rooms[(point.room_id, point.room_type)].append((point.x, point.y))
    by_type = defaultdict(list)
    for (_, room_type), points in rooms.items():
        by_type[room_type].append(_centroid(points))

    def group(types):
        return [center for room_type in types for center in by_type[room_type]]

    width, length = spec.floor.width, spec.floor.length
    horizontal = vertical = 0.0
    if applicable:
        public, private = group(PUBLIC), group(PRIVATE)
        if not public or not private:
            raise ValueError("Expected functional group disappeared during refinement")
        px, py = _centroid(public)
        qx, qy = _centroid(private)
        horizontal, vertical = (qx - px) / width, (qy - py) / length
        if abs(horizontal) > 1 + 1e-9 or abs(vertical) > 1 + 1e-9:
            raise ValueError("Relative position falls outside the prepared floor")
        horizontal = min(1.0, max(-1.0, horizontal))
        vertical = min(1.0, max(-1.0, vertical))

    def horizontal_position(room_type):
        centers = by_type[room_type]
        if not centers:
            if room_type in expected:
                raise ValueError(f"Expected {room_type.value} disappeared during refinement")
            return None
        value = _centroid(centers)[0] / width
        if not -1e-9 <= value <= 1 + 1e-9:
            raise ValueError("Room position falls outside the prepared floor")
        return min(1.0, max(0.0, value))

    hallway_centers = by_type[RoomType.HALLWAY]
    hallways = len(hallway_centers)
    if hallways > prepared.hallway_room_count_range.maximum:
        raise ValueError("Retained hallway count exceeds the prepared maximum")
    non_hallway = [center for kind, centers in by_type.items()
                   if kind is not RoomType.HALLWAY for center in centers]
    diagonal = hypot(width, length)
    return Measures(
        horizontal, vertical, hallways, applicable,
        horizontal_position(RoomType.GARAGE), horizontal_position(RoomType.VERANDA),
        _spread(non_hallway, diagonal), _spread(hallway_centers, diagonal),
    )
