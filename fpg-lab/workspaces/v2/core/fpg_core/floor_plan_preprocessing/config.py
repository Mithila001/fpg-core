from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite

from ..domain import (
    ConstraintStrength,
    HallwayRoomCountRange,
    MatchPolicy,
    RoomType,
)


class RoomSizeSelectionStrategy(str, Enum):
    MAJORITY = "majority"


class ExcessAttachedBathroomPolicy(str, Enum):
    REMOVE = "remove"
    REJECT = "reject"


@dataclass(frozen=True, slots=True)
class RoomCountRule:
    room_type: RoomType
    minimum: int
    maximum: int
    client_selectable: bool = True


@dataclass(frozen=True, slots=True)
class AspectRatioRule:
    label: str
    canonical_value: float


@dataclass(frozen=True, slots=True)
class RoomSizeReference:
    room_type: RoomType
    size: str
    min_width: float
    max_width: float
    min_area: float
    max_area: float


@dataclass(frozen=True, slots=True)
class RoomRelationReference:
    source_room_type: RoomType
    target_room_types: tuple[RoomType, ...]
    match_policy: MatchPolicy | str
    strength: ConstraintStrength | str
    required: bool = True


@dataclass(frozen=True, slots=True)
class PreprocessingConfig:
    room_count_rules: tuple[RoomCountRule, ...]
    supported_aspect_ratios: tuple[AspectRatioRule, ...]
    room_sizes: tuple[RoomSizeReference, ...]
    room_relations: tuple[RoomRelationReference, ...]
    mandatory_room_types: tuple[RoomType, ...]
    floor_area_buffer: float
    hallway_area_buffer: float
    max_hallway_room_count: int
    hallway_min_width: float
    candidate_search_grid_spacing: int
    default_room_size: str
    max_aspect_residual_units: float
    min_aspect_ratio: float = 0.5
    max_aspect_ratio: float = 2.0
    room_size_strategy: RoomSizeSelectionStrategy = RoomSizeSelectionStrategy.MAJORITY
    size_normalization_exclusions: tuple[RoomType, ...] = (RoomType.HALLWAY,)
    excess_attached_bathrooms: ExcessAttachedBathroomPolicy = (
        ExcessAttachedBathroomPolicy.REJECT
    )

    # None retains legacy per-hallway floor budgeting for existing callers.
    required_area_buffer: float | None = None

    hallway_max_width: float | None = None
    garage_minimum_length: float | None = None

    def __post_init__(self) -> None:
        for value, minimum in ((self.hallway_max_width, self.hallway_min_width),
                               (self.garage_minimum_length, 0)):
            if value is not None and (not isfinite(value) or value <= 0 or value < minimum):
                raise ValueError("Invalid hallway width or garage length")

    @property
    def client_room_count_rules(self) -> tuple[RoomCountRule, ...]:
        return tuple(rule for rule in self.room_count_rules if rule.client_selectable)

    @property
    def allowed_client_room_types(self) -> frozenset[RoomType]:
        return frozenset(rule.room_type for rule in self.client_room_count_rules)

    @property
    def hallway_room_count_range(self) -> HallwayRoomCountRange:
        return HallwayRoomCountRange(maximum=self.max_hallway_room_count)


# Temporary source-compatibility name for callers while they move to the complete
# configuration contract.
PreprocessingPolicy = PreprocessingConfig


def canonical_aspect_ratio(
    value: float,
    rules: tuple[AspectRatioRule, ...],
    *,
    tolerance: float = 1e-6,
) -> float | None:
    for rule in rules:
        if abs(value - rule.canonical_value) <= tolerance:
            return rule.canonical_value
    return None


def decode_preprocessing_config(document) -> PreprocessingConfig:
    options = dict(document)
    options["room_count_rules"] = tuple(
        RoomCountRule(**{**item, "room_type": RoomType(item["room_type"])})
        for item in options["room_count_rules"]
    )
    options["supported_aspect_ratios"] = tuple(
        AspectRatioRule(**item) for item in options["supported_aspect_ratios"]
    )
    options["room_sizes"] = tuple(
        RoomSizeReference(**{**item, "room_type": RoomType(item["room_type"])})
        for item in options["room_sizes"]
    )
    options["room_relations"] = tuple(
        RoomRelationReference(
            source_room_type=RoomType(item["source_room_type"]),
            target_room_types=tuple(map(RoomType, item["target_room_types"])),
            match_policy=MatchPolicy(item["match_policy"]),
            strength=ConstraintStrength(item["strength"]),
            required=item.get("required", True),
        )
        for item in options.get("room_relations", ())
    )
    options["mandatory_room_types"] = tuple(map(RoomType, options["mandatory_room_types"]))
    if "size_normalization_exclusions" in options:
        options["size_normalization_exclusions"] = tuple(map(RoomType, options["size_normalization_exclusions"]))
    if "room_size_strategy" in options:
        options["room_size_strategy"] = RoomSizeSelectionStrategy(options["room_size_strategy"])
    if "excess_attached_bathrooms" in options:
        options["excess_attached_bathrooms"] = ExcessAttachedBathroomPolicy(options["excess_attached_bathrooms"])
    return PreprocessingConfig(**options)


def default_preprocessing_config() -> PreprocessingConfig:
    from ..generation_defaults import compiled_generation_document

    return decode_preprocessing_config(compiled_generation_document()["preprocessing"])
