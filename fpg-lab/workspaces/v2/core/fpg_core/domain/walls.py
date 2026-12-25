from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from .floor_plan import FloorPlanRoom
from .floor_plan_spec import RoomId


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


