from __future__ import annotations

from dataclasses import dataclass

from ..config_decode import decode_dataclass
from ..domain import RoomType
from .config import (
    FloorPlanSolverConfig,
    HardConstraintUse,
    PreparationConfig,
    SeedPolicy,
    SeedSource,
    SoftConstraintUse,
    SolverConfig,
)
from .exceptions import InvalidProfileError

# Backward-compatible name for callers that previously treated a profile as
# the complete solver configuration. New code should use FloorPlanSolverConfig.
GenerationProfile = FloorPlanSolverConfig


@dataclass(frozen=True, slots=True)
class DefaultProfileSettings:
    """Central tuning values used to construct the built-in profiles.

    These are starter values, not replacements for project calibration. Length
    values use the same unit as the shared generation specification.
    """

    coordinate_scale: int = 1
    minimum_coverage_ratio: float = 0.6
    minimum_adjacency_overlap: float = 10
    attached_bathroom_minimum_shared_wall: float = 10.0
    initial_max_time_seconds: float = 5.0
    refinement_max_time_seconds: float = 2.0
    refinement_position_tolerance: float = 10
    refinement_size_tolerance: float = 10
    max_hallway_shared_wall: float = 12.0
    hallway_efficiency_weight: float = 1.0
    hallway_area_penalty_multiplier: int = 1
    hallway_preferred_max_length: float | None = 40.0
    hallway_excess_length_penalty_multiplier: int = 5


@dataclass(frozen=True, slots=True)
class ProfileCatalog:
    initial: GenerationProfile
    refinement_a: GenerationProfile
    refinement_b: GenerationProfile

    def by_name(self, name: str) -> GenerationProfile:
        profiles = {
            self.initial.name: self.initial,
            self.refinement_a.name: self.refinement_a,
            self.refinement_b.name: self.refinement_b,
        }
        try:
            return profiles[name]
        except KeyError as exc:
            available = ", ".join(sorted(profiles))
            raise InvalidProfileError(
                f"Unknown profile '{name}'. Available profiles: {available}"
            ) from exc


def _default_hard_constraints(
    settings: DefaultProfileSettings,
) -> tuple[HardConstraintUse, ...]:
    return (
        HardConstraintUse(
            "bathroom_hallway_shared_wall",
            {"maximum_shared_sides": 1, "additional_shared_length": 10.0},
        ),
        HardConstraintUse(
            "aspect_ratio",
            {
                "min_ratio": 0.60,
                "max_ratio": 1.80,
                "hallway_room_types": (RoomType.HALLWAY,),
                "overrides": {
                    RoomType.GARAGE: {
                        "min_ratio": 0.45,
                        "max_ratio": 0.70,
                    },
                    RoomType.VERANDA: {
                        "min_ratio": 1.20,
                        "max_ratio": 3.50,
                    },
                },
            },
        ),
        HardConstraintUse(
            "room_relations",
            {"minimum_overlap": settings.minimum_adjacency_overlap},
        ),
        HardConstraintUse(
            "attached_bathroom_pairing",
            {
                "minimum_shared_wall": (settings.attached_bathroom_minimum_shared_wall),
                "attached_bathroom_room_types": (RoomType.ATTACHED_BATHROOM,),
                "bedroom_room_types": (RoomType.BEDROOM,),
            },
        ),
        HardConstraintUse(
            "minimum_coverage",
            {"ratio": settings.minimum_coverage_ratio},
        ),
        HardConstraintUse(
            "hallway_connectivity",
            {
                "minimum_overlap": settings.minimum_adjacency_overlap,
                "hallway_room_types": (RoomType.HALLWAY,),
                "anchor_room_types": (RoomType.LIVING_ROOM,),
            },
        ),
        HardConstraintUse(
            "hallway_dimensions",
            {
                "hallway_room_types": (RoomType.HALLWAY,),
                "minimum_width": 10,
                "maximum_width": 10,
                "horizontal_span_ratio": 0.5,
                "vertical_span_ratio": 0.5,
            },
        ),
        HardConstraintUse(
            "hallway_parallel_overlap",
            {"horizontal_max_overlap": 40.0, "vertical_max_overlap": 30.0},
        ),
        HardConstraintUse(
            "hallway_shared_wall",
            {
                "hallway_room_types": (RoomType.HALLWAY,),
                "maximum_shared_wall": settings.max_hallway_shared_wall,
            },
        ),
        HardConstraintUse(
            "exterior_wall_exposure",
            {
                "rules": [
                    {
                        "id": "back_exposure",
                        "room_types": [RoomType.HALLWAY, RoomType.KITCHEN],
                        "match": {"policy": "at_least", "count": 1},
                        "requirement": {
                            "side": "back",
                            "coverage": "minimum_continuous_length",
                            "minimum_length": 10.0,
                        },
                    },
                    {
                        "id": "garage_placement",
                        "room_types": [RoomType.GARAGE],
                        "match": {"policy": "all"},
                        "requirement": {
                            "all": [
                                {"side": "front", "coverage": "full_wall"},
                                {
                                    "any": [
                                        {"side": "left", "coverage": "full_wall"},
                                        {"side": "right", "coverage": "full_wall"},
                                    ]
                                },
                            ]
                        },
                    },
                    {
                        "id": "veranda_front",
                        "room_types": [RoomType.VERANDA],
                        "match": {"policy": "all"},
                        "requirement": {"side": "front", "coverage": "full_wall"},
                    },
                ]
            },
        ),
        HardConstraintUse(
            "front_wall_setback",
            {
                "rules": [
                    {"room_types": [RoomType.GARAGE], "maximum_setback": 10},
                    {"room_types": [RoomType.VERANDA], "maximum_setback": 5},
                    {
                        "room_types": [RoomType.LIVING_ROOM],
                        "maximum_setback": 10,
                        "when": {"room_type": RoomType.VERANDA, "exists": False},
                    },
                ]
            },
        ),
        HardConstraintUse(
            "living_room_front",
            {
                "rules": [
                    {
                        "id": "living_room_front",
                        "room_types": [RoomType.LIVING_ROOM],
                        "match": {"policy": "all"},
                        "requirement": {"side": "front", "coverage": "full_wall"},
                    }
                ]
            },
        ),
    )


def _hallway_efficiency_use(settings: DefaultProfileSettings) -> SoftConstraintUse:
    return SoftConstraintUse(
        "hallway_efficiency",
        weight=settings.hallway_efficiency_weight,
        settings={
            "hallway_room_types": (RoomType.HALLWAY,),
            "area_penalty_multiplier": settings.hallway_area_penalty_multiplier,
        },
    )


def decode_solver_profiles(document) -> ProfileCatalog:
    """Build solver stage configurations from a validated profile document."""
    from typing import Any

    def room_type(value: Any, path: str) -> RoomType:
        try:
            return RoomType(value)
        except ValueError as exc:
            raise InvalidProfileError(f"{path} has an invalid room type: {value!r}") from exc

    def settings(value: Any, path: str, key: str | None = None) -> Any:
        if key is not None and (key == "room_types" or key.endswith("_room_types")):
            if not isinstance(value, (list, tuple)):
                raise InvalidProfileError(f"{path} must be a room-type list")
            return tuple(
                room_type(item, f"{path}[{index}]") for index, item in enumerate(value)
            )
        if key in {"room_type", "compared_type", "reference_type"}:
            return room_type(value, path)
        if key == "overrides":
            return {
                room_type(item_key, path): settings(item_value, f"{path}.{item_key}")
                for item_key, item_value in value.items()
            }
        if isinstance(value, dict):
            return {
                item_key: settings(item_value, f"{path}.{item_key}", item_key)
                for item_key, item_value in value.items()
            }
        if isinstance(value, list):
            return tuple(settings(item, f"{path}[{index}]") for index, item in enumerate(value))
        return value

    def stage(item):
        return FloorPlanSolverConfig(
            name=item["name"],
            hard_constraints=tuple(
                HardConstraintUse(use["key"], settings(use.get("settings", {}), use["key"]))
                for use in item["hard_constraints"]
            ),
            soft_constraints=tuple(
                SoftConstraintUse(use["key"], use["weight"], settings(use.get("settings", {}), use["key"]))
                for use in item["soft_constraints"]
            ),
            solver=decode_dataclass(SolverConfig, item.get("solver", {})),
            preparation=decode_dataclass(PreparationConfig, item.get("preparation", {})),
            seed=decode_dataclass(SeedPolicy, item.get("seed", {})),
            hallway_count_range=item.get("hallway_count_range"),
        )

    return ProfileCatalog(*(stage(document[name]) for name in ("initial", "refinement_a", "refinement_b")))


def build_default_profiles(
    settings: DefaultProfileSettings | None = None,
) -> ProfileCatalog:
    if settings is None:
        from ..generation_defaults import compiled_generation_document

        return decode_solver_profiles(compiled_generation_document()["floor_plan_solver"])
    cfg = settings
    preparation = PreparationConfig(coordinate_scale=cfg.coordinate_scale)
    hard = _default_hard_constraints(cfg)
    kitchen_exposure = SoftConstraintUse(
        "exterior_wall_exposure",
        weight=1.0,
        settings={
            "rules": [
                {
                    "id": "kitchen_back_exposure",
                    "room_types": [RoomType.KITCHEN],
                    "match": {"policy": "at_least", "count": 1},
                    "requirement": {
                        "side": "back",
                        "coverage": "minimum_continuous_length",
                        "minimum_length": 10.0,
                    },
                }
            ]
        },
    )

    initial = GenerationProfile(
        name="initial_generation",
        hard_constraints=hard,
        soft_constraints=(
            SoftConstraintUse("room_size_relations", weight=1.0),
            SoftConstraintUse(
                "room_relations",
                weight=1.0,
                settings={"minimum_overlap": cfg.minimum_adjacency_overlap},
            ),
            SoftConstraintUse(
                "floor_cluster_position",
                weight=1.0,
                settings={
                    "horizontal_multiplier": 1,
                    "front_multiplier": 0,
                },
            ),
            SoftConstraintUse("dead_space", weight=1.0),
            _hallway_efficiency_use(cfg),
            SoftConstraintUse("bathroom_depth", weight=1.0),
            kitchen_exposure,
        ),
        solver=SolverConfig(max_time_seconds=cfg.initial_max_time_seconds),
        preparation=preparation,
        seed=SeedPolicy(
            source=SeedSource.CANDIDATE_HINTS,
            require_source=False,
            apply_hints=True,
        ),
    )

    refinement_a = GenerationProfile(
        name="refinement_a",
        hard_constraints=hard,
        soft_constraints=(
            SoftConstraintUse("room_size_relations", weight=1.0),
            SoftConstraintUse(
                "room_relations",
                weight=1.0,
                settings={"minimum_overlap": cfg.minimum_adjacency_overlap},
            ),
            SoftConstraintUse(
                "seed_stability",
                weight=1.0,
                settings={"position_multiplier": 2, "size_multiplier": 1},
            ),
            SoftConstraintUse(
                "floor_cluster_position",
                weight=1.0,
                settings={
                    "horizontal_multiplier": 1,
                    "front_multiplier": 0,
                },
            ),
            SoftConstraintUse("dead_space", weight=1.0),
            _hallway_efficiency_use(cfg),
            SoftConstraintUse("bathroom_depth", weight=1.0),
            kitchen_exposure,
        ),
        solver=SolverConfig(max_time_seconds=cfg.refinement_max_time_seconds),
        preparation=preparation,
        seed=SeedPolicy(
            source=SeedSource.EXISTING_FLOOR_PLAN,
            require_source=True,
            apply_hints=True,
            position_tolerance=cfg.refinement_position_tolerance,
            size_tolerance=cfg.refinement_size_tolerance,
        ),
    )

    refinement_b = GenerationProfile(
        name="refinement_b",
        hard_constraints=hard,
        soft_constraints=(
            SoftConstraintUse("room_size_relations", weight=1.0),
            SoftConstraintUse(
                "room_relations",
                weight=1.0,
                settings={"minimum_overlap": cfg.minimum_adjacency_overlap},
            ),
            SoftConstraintUse(
                "seed_stability",
                weight=1.0,
                settings={"position_multiplier": 2, "size_multiplier": 2},
            ),
            SoftConstraintUse("dead_space", weight=1.0),
            _hallway_efficiency_use(cfg),
            SoftConstraintUse("bathroom_depth", weight=1.0),
            kitchen_exposure,
        ),
        solver=SolverConfig(max_time_seconds=cfg.refinement_max_time_seconds),
        preparation=preparation,
        seed=SeedPolicy(
            source=SeedSource.EXISTING_FLOOR_PLAN,
            require_source=True,
            apply_hints=True,
            position_tolerance=cfg.refinement_position_tolerance / 2,
            size_tolerance=cfg.refinement_size_tolerance / 2,
        ),
    )

    return ProfileCatalog(
        initial=initial,
        refinement_a=refinement_a,
        refinement_b=refinement_b,
    )


DEFAULT_PROFILES = build_default_profiles()
INITIAL_GENERATION_PROFILE = DEFAULT_PROFILES.initial
REFINEMENT_A_PROFILE = DEFAULT_PROFILES.refinement_a
REFINEMENT_B_PROFILE = DEFAULT_PROFILES.refinement_b
