"""Validated assumptions used to prepare natural ventilation networks."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite

from ..domain import OpeningPurpose, OpeningType, RoomType


class VentilationScenario(StrEnum):
    NORMAL_USE = "normal_use"
    OPEN_HOUSE = "open_house"


class OpeningCategory(StrEnum):
    GENERAL_WINDOW = "general_window"
    BATHROOM_WINDOW = "bathroom_window"
    INTERNAL_DOOR = "internal_door"
    BATHROOM_DOOR = "bathroom_door"
    ATTACHED_BATHROOM_DOOR = "attached_bathroom_door"
    CASED_OPENING = "cased_opening"
    MAIN_ENTRANCE = "main_entrance"
    SECONDARY_ENTRANCE = "secondary_entrance"
    OPEN_GARAGE_ENTRANCE = "open_garage_entrance"
    VIRTUAL_HALLWAY_PASSAGE = "virtual_hallway_passage"


class WindDirection(StrEnum):
    FRONT = "front"
    FRONT_LEFT = "front_left"
    LEFT = "left"
    BACK_LEFT = "back_left"
    BACK = "back"
    BACK_RIGHT = "back_right"
    RIGHT = "right"
    FRONT_RIGHT = "front_right"


@dataclass(frozen=True, slots=True)
class PassageResistanceConfig:
    coefficient: float = 0.08
    bend_coefficient: float = 0.5

    def __post_init__(self) -> None:
        if not isfinite(self.coefficient) or self.coefficient <= 0:
            raise ValueError("passage friction coefficient must be finite and positive")
        if not isfinite(self.bend_coefficient) or self.bend_coefficient < 0:
            raise ValueError("bend coefficient must be finite and non-negative")


_DEFAULT_AVAILABILITY = {
    OpeningCategory.GENERAL_WINDOW: (0.5, 1.0),
    OpeningCategory.BATHROOM_WINDOW: (0.5, 1.0),
    OpeningCategory.INTERNAL_DOOR: (0.5, 1.0),
    OpeningCategory.BATHROOM_DOOR: (0.02, 1.0),
    OpeningCategory.ATTACHED_BATHROOM_DOOR: (0.02, 1.0),
    OpeningCategory.CASED_OPENING: (1.0, 1.0),
    OpeningCategory.MAIN_ENTRANCE: (0.0, 1.0),
    OpeningCategory.SECONDARY_ENTRANCE: (0.0, 1.0),
    OpeningCategory.OPEN_GARAGE_ENTRANCE: (1.0, 1.0),
    OpeningCategory.VIRTUAL_HALLWAY_PASSAGE: (1.0, 1.0),
}
_DEFAULT_DISCHARGE = {
    OpeningCategory.GENERAL_WINDOW: 0.60,
    OpeningCategory.BATHROOM_WINDOW: 0.60,
    OpeningCategory.INTERNAL_DOOR: 0.65,
    OpeningCategory.BATHROOM_DOOR: 0.65,
    OpeningCategory.ATTACHED_BATHROOM_DOOR: 0.65,
    OpeningCategory.CASED_OPENING: 0.65,
    OpeningCategory.MAIN_ENTRANCE: 0.65,
    OpeningCategory.SECONDARY_ENTRANCE: 0.65,
    OpeningCategory.OPEN_GARAGE_ENTRANCE: 0.65,
}


@dataclass(frozen=True, slots=True)
class VentilationConfig:
    ceiling_height_m: float = 2.8
    standard_door_height_m: float = 2.1
    cased_opening_height_m: float = 2.1
    general_window_height_m: float = 1.2
    bathroom_window_height_m: float = 0.6
    open_garage_entrance_height_m: float = 2.4
    project_units_per_meter: int = 10
    max_straight_hallway_section_length_m: float | None = None
    reference_wind_speed_mps: float = 2.0
    air_density_kg_m3: float = 1.2
    wind_facing_pressure_coefficient: float = 0.60
    side_facing_pressure_coefficient: float = -0.50
    opposite_facing_pressure_coefficient: float = -0.30
    wind_direction_weights: tuple[tuple[WindDirection, float], ...] = field(
        default_factory=lambda: tuple((direction, 1 / 8) for direction in WindDirection)
    )
    availability: tuple[tuple[OpeningCategory, float, float], ...] = field(
        default_factory=lambda: tuple(
            (category, *values) for category, values in _DEFAULT_AVAILABILITY.items()
        )
    )
    discharge_coefficients: tuple[tuple[OpeningCategory, float], ...] = field(
        default_factory=lambda: tuple(_DEFAULT_DISCHARGE.items())
    )
    passage_resistance: PassageResistanceConfig = field(default_factory=PassageResistanceConfig)
    scenario: VentilationScenario = VentilationScenario.NORMAL_USE

    def __post_init__(self) -> None:
        if not isinstance(self.scenario, VentilationScenario):
            raise ValueError("scenario must be a VentilationScenario")
        dimensions = (
            self.ceiling_height_m, self.standard_door_height_m,
            self.cased_opening_height_m, self.general_window_height_m,
            self.bathroom_window_height_m, self.open_garage_entrance_height_m,
            self.air_density_kg_m3,
        )
        if any(not isfinite(value) or value <= 0 for value in dimensions):
            raise ValueError("physical dimensions and environmental values must be finite and positive")
        if max(
            self.standard_door_height_m, self.cased_opening_height_m,
            self.general_window_height_m, self.bathroom_window_height_m,
            self.open_garage_entrance_height_m,
        ) > self.ceiling_height_m:
            raise ValueError("opening heights cannot exceed ceiling_height_m")
        if not isfinite(self.reference_wind_speed_mps) or self.reference_wind_speed_mps < 0:
            raise ValueError("reference_wind_speed_mps must be finite and non-negative")
        if type(self.project_units_per_meter) is not int or self.project_units_per_meter <= 0:
            raise ValueError("project_units_per_meter must be a positive integer")
        if self.max_straight_hallway_section_length_m is not None and (
            not isfinite(self.max_straight_hallway_section_length_m)
            or self.max_straight_hallway_section_length_m <= 0
        ):
            raise ValueError("max_straight_hallway_section_length_m must be positive when set")
        if any(not isfinite(v) for v in (
            self.wind_facing_pressure_coefficient, self.side_facing_pressure_coefficient,
            self.opposite_facing_pressure_coefficient,
        )):
            raise ValueError("pressure coefficients must be finite")
        weights = dict(self.wind_direction_weights)
        if (
            len(self.wind_direction_weights) != len(WindDirection)
            or len(weights) != len(WindDirection)
            or set(weights) != set(WindDirection)
            or any(not isfinite(v) or v < 0 for v in weights.values())
        ):
            raise ValueError("wind weights must define all eight directions with non-negative values")
        if abs(sum(weights.values()) - 1.0) > 1e-9:
            raise ValueError("wind direction weights must sum to one")
        if set(category for category, _, _ in self.availability) != set(OpeningCategory):
            raise ValueError("availability must define every opening category exactly once")
        if len(self.availability) != len(OpeningCategory) or any(
            not 0 <= normal <= 1 or not 0 <= open_house <= 1
            for _, normal, open_house in self.availability
        ):
            raise ValueError("availability factors must be unique and in [0, 1]")
        if set(category for category, _ in self.discharge_coefficients) != set(_DEFAULT_DISCHARGE):
            raise ValueError("discharge coefficients must define every physical opening category")
        if len(self.discharge_coefficients) != len(_DEFAULT_DISCHARGE) or any(
            not isfinite(value) or not 0 < value <= 1
            for _, value in self.discharge_coefficients
        ):
            raise ValueError("discharge coefficients must be unique and in (0, 1]")

    def availability_factor(self, category: OpeningCategory) -> float:
        return next(
            normal_use if self.scenario is VentilationScenario.NORMAL_USE else open_house
            for kind, normal_use, open_house in self.availability
            if kind is category
        )

    def discharge_coefficient(self, category: OpeningCategory) -> float:
        return dict(self.discharge_coefficients)[category]

    def opening_height(self, category: OpeningCategory) -> float:
        if category is OpeningCategory.GENERAL_WINDOW:
            return self.general_window_height_m
        if category is OpeningCategory.BATHROOM_WINDOW:
            return self.bathroom_window_height_m
        if category is OpeningCategory.CASED_OPENING:
            return self.cased_opening_height_m
        if category is OpeningCategory.OPEN_GARAGE_ENTRANCE:
            return self.open_garage_entrance_height_m
        return self.standard_door_height_m


def classify_opening(opening_type: OpeningType, purpose: OpeningPurpose, room_types: tuple[RoomType, ...]) -> OpeningCategory:
    if opening_type is OpeningType.WINDOW:
        return OpeningCategory.BATHROOM_WINDOW if any(
            room_type in (RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM) for room_type in room_types
        ) else OpeningCategory.GENERAL_WINDOW
    if purpose is OpeningPurpose.CASED_OPENING:
        return OpeningCategory.CASED_OPENING
    if purpose is OpeningPurpose.MAIN_ENTRANCE:
        return OpeningCategory.MAIN_ENTRANCE
    if purpose is OpeningPurpose.SECONDARY_ENTRANCE:
        return OpeningCategory.SECONDARY_ENTRANCE
    if RoomType.ATTACHED_BATHROOM in room_types:
        return OpeningCategory.ATTACHED_BATHROOM_DOOR
    if RoomType.BATHROOM in room_types:
        return OpeningCategory.BATHROOM_DOOR
    return OpeningCategory.INTERNAL_DOOR


@dataclass(frozen=True, slots=True)
class PressureSolverConfig:
    max_iterations: int = 100
    absolute_airflow_tolerance_m3_s: float = 1e-5
    relative_airflow_tolerance: float = 1e-4
    pressure_regularization_pa: float = 1e-4
    minimum_damping: float = 1 / 1024

    def __post_init__(self) -> None:
        if type(self.max_iterations) is not int or self.max_iterations < 1:
            raise ValueError("max_iterations must be a positive integer")
        if (
            not isfinite(self.absolute_airflow_tolerance_m3_s)
            or self.absolute_airflow_tolerance_m3_s <= 0
        ):
            raise ValueError("absolute airflow tolerance must be finite and positive")
        if not isfinite(self.relative_airflow_tolerance) or self.relative_airflow_tolerance < 0:
            raise ValueError("relative airflow tolerance must be finite and non-negative")
        if not isfinite(self.pressure_regularization_pa) or self.pressure_regularization_pa <= 0:
            raise ValueError("pressure regularization must be finite and positive")
        if not isfinite(self.minimum_damping) or not 0 < self.minimum_damping <= 1:
            raise ValueError("minimum_damping must be in (0, 1]")


@dataclass(frozen=True, slots=True)
class PhysicalMetricsConfig:
    stagnant_airflow_tolerance_m3_s: float = 1e-10
    conservation_residual_tolerance_m3_s: float = 1e-4

    def __post_init__(self) -> None:
        for name, value in (
            ("stagnant_airflow_tolerance_m3_s", self.stagnant_airflow_tolerance_m3_s),
            ("conservation_residual_tolerance_m3_s", self.conservation_residual_tolerance_m3_s),
        ):
            if not isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")
