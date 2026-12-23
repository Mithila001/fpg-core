"""Validated, trial-local search settings and archive descriptors."""

from dataclasses import dataclass
from math import isfinite, prod

from fpg_core.domain import RoomType

PUBLIC = frozenset((RoomType.LIVING_ROOM, RoomType.DINING_ROOM, RoomType.KITCHEN))
PRIVATE = frozenset((RoomType.BEDROOM, RoomType.ATTACHED_BATHROOM))

MANIFEST_VERSION = 3

# Stable order defines archive addresses and serialized measure arrays.
DESCRIPTOR_NAMES = {
    "horizontal": "Relative X",
    "vertical": "Relative Y",
    "hallway_count": "Retained hallways",
    "garage_x": "Garage X",
    "veranda_x": "Veranda X",
    "room_spread": "Room spread",
    "hallway_spread": "Hallway spread",
}


def descriptor_text(measures):
    """Format recorded measurements; older runs omit unrecorded descriptors."""
    return [
        (label, "N/A" if value is None or (
            key in ("horizontal", "vertical") and not measures.get("relative_applicable", True)
        ) else str(int(value)) if key == "hallway_count" else f"{value:.3f}")
        for key, label in DESCRIPTOR_NAMES.items()
        if key in measures
        for value in (measures[key],)
    ]


@dataclass(frozen=True)
class Settings:
    evaluations: int = 1000
    seconds: float = 60.0
    batch_size: int = 16
    seed: int = 42
    coordinate_sigma: float = 1.5
    hallway_sigma: float = 1.0
    horizontal_bins: int = 3
    vertical_bins: int = 3
    diagnostics: bool = False
    garage_bins: int = 3
    veranda_bins: int = 3
    room_spread_bins: int = 3
    hallway_spread_bins: int = 3

    def __post_init__(self):
        for name in (
            "evaluations", "batch_size", "horizontal_bins", "vertical_bins",
            "garage_bins", "veranda_bins", "room_spread_bins", "hallway_spread_bins",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if type(self.seed) is not int or not 0 <= self.seed < 2**32:
            raise ValueError("seed must be an integer from 0 to 2**32 - 1")
        for name in ("seconds", "coordinate_sigma", "hallway_sigma"):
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

    def axes(self, prepared):
        rooms = prepared.generation_spec.rooms
        types = {room.room_type for room in rooms}
        relative = bool(types & PUBLIC) and bool(types & PRIVATE)
        maximum = prepared.hallway_room_count_range.maximum

        def axis(key, description, bins, applicable=True, limits=(0.0, 1.0), archive_range=None):
            return {
                "key": key, "name": DESCRIPTOR_NAMES[key], "description": description,
                "min": limits[0] if applicable else 0.0,
                "max": limits[1] if applicable else 0.0,
                "kind": "position" if applicable else "na",
                "bins": bins if applicable else 1, "range": archive_range or limits,
            }

        axes = [
            axis("horizontal", "Private relative to public: left to right",
                 self.horizontal_bins, relative, (-1.0, 1.0), (-0.5, 0.5)),
            axis("vertical", "Private relative to public: front to rear",
                 self.vertical_bins, relative, (-1.0, 1.0), (-0.5, 0.5)),
            {
                "key": "hallway_count", "name": DESCRIPTOR_NAMES["hallway_count"],
                "description": "Number after circulation", "min": 0, "max": maximum,
                "kind": "count", "bins": maximum + 1, "range": (-0.5, maximum + 0.5),
            },
            axis("garage_x", "Garage centroid from left to right", self.garage_bins,
                 RoomType.GARAGE in types),
            axis("veranda_x", "Veranda centroid from left to right", self.veranda_bins,
                 RoomType.VERANDA in types),
            axis("room_spread", "Mean pairwise distance of non-hallway room centroids / floor diagonal",
                 self.room_spread_bins, len({r.id for r in rooms if r.room_type is not RoomType.HALLWAY}) >= 2),
            axis("hallway_spread", "Mean pairwise distance of retained hallway centroids / floor diagonal",
                 self.hallway_spread_bins, maximum >= 2),
        ]
        if prod(a["bins"] for a in axes) > 10000:
            raise ValueError("Archive exceeds the 10,000-cell safeguard; reduce spatial or spread bins")
        return axes

    def dimensions(self, prepared):
        return tuple(a["bins"] for a in self.axes(prepared))
