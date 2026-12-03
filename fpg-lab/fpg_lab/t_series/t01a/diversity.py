"""T01A relative functional-group descriptors, independent of scoring."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from fpg_core.domain import RoomType

from .config import PRIVATE, PUBLIC


@dataclass(frozen=True)
class Measures:
    horizontal: float
    vertical: float
    hallway_count: int
    relative_applicable: bool


def measure(prepared, candidate) -> Measures:
    expected = {room.room_type for room in prepared.generation_spec.rooms}
    applicable = bool(expected & PUBLIC) and bool(expected & PRIVATE)
    rooms = defaultdict(list)
    for point in candidate.points:
        if point.room_type in PUBLIC | PRIVATE:
            rooms[(point.room_id, point.room_type)].append((point.x, point.y))
    groups = []
    for types in (PUBLIC, PRIVATE):
        centers = [
            (sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points))
            for (_, room_type), points in rooms.items()
            if room_type in types
        ]
        if applicable and not centers:
            raise ValueError("Expected functional group disappeared during refinement")
        groups.append(centers)
    horizontal = vertical = 0.0
    if applicable:
        public, private = groups
        horizontal = (
            sum(x for x, _ in private) / len(private) - sum(x for x, _ in public) / len(public)
        ) / prepared.generation_spec.floor.width
        vertical = (
            sum(y for _, y in private) / len(private) - sum(y for _, y in public) / len(public)
        ) / prepared.generation_spec.floor.length
        if abs(horizontal) > 1 + 1e-9 or abs(vertical) > 1 + 1e-9:
            raise ValueError("Relative position falls outside the prepared floor")
        horizontal = min(1.0, max(-1.0, horizontal))
        vertical = min(1.0, max(-1.0, vertical))
    hallways = len({p.room_id for p in candidate.points if p.room_type is RoomType.HALLWAY})
    if hallways > prepared.hallway_room_count_range.maximum:
        raise ValueError("Retained hallway count exceeds the prepared maximum")
    return Measures(horizontal, vertical, hallways, applicable)
