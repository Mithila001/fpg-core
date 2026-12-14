from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from ..domain import (
    FloorPlanRoom,
    OpeningPurpose,
    OpeningType,
    RoomId,
    RoomType,
)


class WallOrientation(str, Enum):
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"


class WallKind(str, Enum):
    EXTERIOR = "exterior"
    SHARED = "shared"


class WallSide(str, Enum):
    SOUTH = "south"
    EAST = "east"
    NORTH = "north"
    WEST = "west"


@dataclass(frozen=True, slots=True)
class AnalyzedWall:
    id: str
    orientation: WallOrientation
    fixed_coordinate: int
    start: int
    end: int
    kind: WallKind
    room_ids: tuple[RoomId, ...]
    exterior_side: WallSide | None = None

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass(frozen=True, slots=True)
class PreparedFloorPlan:
    walls: tuple[AnalyzedWall, ...]
    rooms_by_id: Mapping[RoomId, FloorPlanRoom]
    scale: int

    def wall_by_id(self) -> dict[str, AnalyzedWall]:
        return {wall.id: wall for wall in self.walls}


@dataclass(frozen=True, slots=True)
class PlacementOption:
    id: str
    wall_id: str
    width: int
    preference_rank: int = 0
    undersized: bool = False


@dataclass(frozen=True, slots=True)
class OpeningDemand:
    id: str
    feature_id: str
    opening_type: OpeningType
    purpose: OpeningPurpose
    room_ids: tuple[RoomId, ...]
    options: tuple[PlacementOption, ...]
    objective_tier: str
    category: str


def physical_wall_key(
    prepared: PreparedFloorPlan, wall: AnalyzedWall, room_id: RoomId
) -> tuple[WallOrientation, int, int, int]:
    """Identify a continuous physical room edge, independent of atomic shared spans."""
    points = prepared.rooms_by_id[room_id].boundary.points
    spans = []
    for first, second in zip(points, (*points[1:], points[0]), strict=True):
        x1, y1 = round(first.x * prepared.scale), round(first.y * prepared.scale)
        x2, y2 = round(second.x * prepared.scale), round(second.y * prepared.scale)
        if wall.orientation is WallOrientation.HORIZONTAL and y1 == y2 == wall.fixed_coordinate:
            spans.append(tuple(sorted((x1, x2))))
        elif wall.orientation is WallOrientation.VERTICAL and x1 == x2 == wall.fixed_coordinate:
            spans.append(tuple(sorted((y1, y2))))
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    start, end = next(
        ((start, end) for start, end in merged if start <= wall.start and wall.end <= end),
        (wall.start, wall.end),
    )
    return wall.orientation, wall.fixed_coordinate, start, end



def hallways_without_living_route(
    rooms: Mapping[RoomId, FloorPlanRoom],
    adjacency: Mapping[RoomId, set[RoomId]],
) -> tuple[RoomId, ...]:
    """Hallways lacking a living-room route with at most one intermediary hall."""
    living = {room_id for room_id, room in rooms.items() if room.room_type is RoomType.LIVING_ROOM}
    halls = {room_id for room_id, room in rooms.items() if room.room_type is RoomType.HALLWAY}
    direct = {hall for hall in halls if adjacency.get(hall, set()) & living}
    reached = direct | {hall for hall in halls if adjacency.get(hall, set()) & direct}
    return tuple(sorted(halls - reached))
