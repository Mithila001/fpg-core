"""Configuration for physical floor-plan geometry and quantity assumptions."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite


@dataclass(frozen=True, slots=True)
class TileDimensions:
    """Tile width and length in project units (10 project units per metre)."""

    width: float
    length: float


@dataclass(frozen=True, slots=True)
class FloorPlanQuantitiesConfig:
    """Physical dimensions use project units horizontally and metres vertically."""

    wall_thickness: float = 1.5
    wall_height: float = 2.8
    door_height: float = 2.1
    cased_opening_height: float = 2.1
    window_height: float = 1.2
    window_sill_height: float = 0.9
    bathroom_window_height: float = 0.6
    bathroom_window_sill_height: float = 1.5
    general_floor_tiles: TileDimensions = field(default_factory=lambda: TileDimensions(6.0, 6.0))
    bathroom_floor_tiles: TileDimensions = field(default_factory=lambda: TileDimensions(3.0, 3.0))
    bathroom_wall_tiles: TileDimensions = field(default_factory=lambda: TileDimensions(3.0, 6.0))
    bathroom_tiling_height: float = 2.1
    general_floor_tile_wastage: float = 0.10
    bathroom_floor_tile_wastage: float = 0.10
    bathroom_wall_tile_wastage: float = 0.10
    skirting_wastage: float = 0.10

    def __post_init__(self) -> None:
        bounded = {
            "wall_thickness": (self.wall_thickness, 1.0, 3.0),
            "wall_height": (self.wall_height, 2.4, 3.6),
            "door_height": (self.door_height, 1.9, 2.4),
            "cased_opening_height": (self.cased_opening_height, 1.9, 2.4),
            "window_height": (self.window_height, 0.3, 1.8),
            "bathroom_window_height": (self.bathroom_window_height, 0.3, 0.9),
            "bathroom_tiling_height": (self.bathroom_tiling_height, 0.3, 3.6),
        }
        for name, (value, minimum, maximum) in bounded.items():
            if not isfinite(value) or not minimum <= value <= maximum:
                raise ValueError(f"{name} must be finite and in [{minimum}, {maximum}]")
        for name, value in (
            ("window_sill_height", self.window_sill_height),
            ("bathroom_window_sill_height", self.bathroom_window_sill_height),
        ):
            minimum = 0.3 if name == "window_sill_height" else 0.6
            if not isfinite(value) or value < minimum:
                raise ValueError(f"{name} must be finite and at least {minimum}")
        for name, value in (
            ("general_floor_tile_wastage", self.general_floor_tile_wastage),
            ("bathroom_floor_tile_wastage", self.bathroom_floor_tile_wastage),
            ("bathroom_wall_tile_wastage", self.bathroom_wall_tile_wastage),
            ("skirting_wastage", self.skirting_wastage),
        ):
            if not isfinite(value) or not 0 <= value <= 0.25:
                raise ValueError(f"{name} must be finite and in [0, 0.25]")
        if self.door_height > self.wall_height:
            raise ValueError("door_height cannot exceed wall_height")
        if self.cased_opening_height > self.wall_height:
            raise ValueError("cased_opening_height cannot exceed wall_height")
        if self.window_sill_height + self.window_height > self.wall_height:
            raise ValueError("window sill plus height cannot exceed wall_height")
        if self.bathroom_window_sill_height + self.bathroom_window_height > self.wall_height:
            raise ValueError("bathroom window sill plus height cannot exceed wall_height")
        if self.bathroom_tiling_height > self.wall_height:
            raise ValueError("bathroom_tiling_height cannot exceed wall_height")
        for name, dimensions, minimum, maximum in (
            ("general_floor_tiles", self.general_floor_tiles, 2.0, 12.0),
            ("bathroom_floor_tiles", self.bathroom_floor_tiles, 1.0, 6.0),
            ("bathroom_wall_tiles", self.bathroom_wall_tiles, 1.0, 12.0),
        ):
            for side, value in (("width", dimensions.width), ("length", dimensions.length)):
                if not isfinite(value) or not minimum <= value <= maximum:
                    raise ValueError(f"{name}.{side} must be finite and in [{minimum}, {maximum}]")


DEFAULT_QUANTITIES_CONFIG = FloorPlanQuantitiesConfig()
