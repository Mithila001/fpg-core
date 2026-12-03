"""Validated, trial-local search settings."""

from dataclasses import dataclass
from math import isfinite

from fpg_core.domain import RoomType

PUBLIC = frozenset((RoomType.LIVING_ROOM, RoomType.DINING_ROOM, RoomType.KITCHEN))
PRIVATE = frozenset((RoomType.BEDROOM, RoomType.ATTACHED_BATHROOM))


@dataclass(frozen=True)
class Settings:
    engine: str = "map_elites"
    evaluations: int = 1000
    seconds: float = 60.0
    batch_size: int = 16
    seed: int = 42
    coordinate_sigma: float = 1.5
    hallway_sigma: float = 1.0
    horizontal_bins: int = 3
    vertical_bins: int = 3
    elite_count: int = 5
    solver_attempts: int = 0
    solver_seconds: float = 60.0
    diagnostics: bool = False

    def __post_init__(self):
        if self.engine not in ("map_elites", "optuna"):
            raise ValueError("Engine must be map_elites or optuna")
        for name in (
            "evaluations",
            "batch_size",
            "horizontal_bins",
            "vertical_bins",
            "elite_count",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if type(self.seed) is not int or not 0 <= self.seed < 2**32:
            raise ValueError("seed must be an integer from 0 to 2**32 - 1")
        if (
            type(self.solver_attempts) is not int
            or not 0 <= self.solver_attempts <= self.elite_count
        ):
            raise ValueError("solver_attempts must be between zero and elite_count")
        for name in ("seconds", "solver_seconds", "coordinate_sigma", "hallway_sigma"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or value <= 0
            ):
                raise ValueError(f"{name} must be positive and finite")
        if self.batch_size > 10000 or self.evaluations > 1000000:
            raise ValueError("Search limits exceed the trial safeguard")

    def dimensions(self, prepared):
        types = {room.room_type for room in prepared.generation_spec.rooms}
        applicable = bool(types & PUBLIC) and bool(types & PRIVATE)
        dimensions = (
            self.horizontal_bins if applicable else 1,
            self.vertical_bins if applicable else 1,
            prepared.hallway_room_count_range.maximum + 1,
        )
        if dimensions[0] * dimensions[1] * dimensions[2] > 10000:
            raise ValueError("Archive exceeds the 10,000-cell safeguard; reduce spatial bins")
        return dimensions
