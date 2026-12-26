"""Consumer-facing configuration document decoding and serialization."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from enum import Enum
from math import isfinite
from typing import Any, get_args, get_type_hints

from .config import BuildableSpaceConfig, FpgCoreConfig, validate_fpg_core_config
from .config_decode import decode_dataclass
from .floor_plan_openings.profiles import decode_opening_config
from .floor_plan_post_processing.profiles import decode_post_processing_profile
from .floor_plan_preprocessing.config import decode_preprocessing_config
from .floor_plan_scoring.defaults import (
    decode_scoring_config as decode_floor_plan_scoring,
)
from .floor_plan_solver.profiles import decode_solver_profiles
from .generation_defaults import compiled_generation_document

__all__ = [
    "decode_configuration_document",
    "decode_fpg_core_config",
    "configuration_to_document",
]


def decode_configuration_document(model: type, document: object) -> Any:
    """Decode a fully typed config dataclass; reject untyped ``Any`` fields.

    Feature settings stored as ``Any`` need their feature registry decoder to
    restore enum and settings types without changing meaning.
    """
    if _contains_any(model, set()):
        raise TypeError(
            f"{model.__name__} has Any-typed settings; use its feature decoder"
        )
    return decode_dataclass(model, document)


def _contains_any(annotation: object, seen: set[type]) -> bool:
    if annotation is Any:
        return True
    if isinstance(annotation, type) and is_dataclass(annotation):
        if annotation in seen:
            return False
        seen.add(annotation)
        return any(
            _contains_any(item, seen)
            for item in get_type_hints(annotation).values()
        )
    return any(_contains_any(item, seen) for item in get_args(annotation))


def decode_fpg_core_config(
    document: object,
    *,
    buildable_space: BuildableSpaceConfig,
) -> FpgCoreConfig:
    """Decode a customized generation document into validated Core inputs.

    Buildable-space policy is consumer-owned and must be supplied explicitly.
    Derived preprocessing and solver values are resolved using the same compiler
    as the built-in defaults.
    """
    if not isinstance(document, dict):
        raise TypeError("configuration document must be an object")
    allowed = {
        "project_units_per_meter", "preprocessing", "floor_plan_solver",
        "post_processing", "floor_plan_scoring", "generation_policy",
        "candidate_search", "floor_plan_quantities",
    }
    unknown = document.keys() - allowed
    if unknown:
        raise ValueError("Unknown configuration fields: " + ", ".join(sorted(unknown)))
    if not isinstance(buildable_space, BuildableSpaceConfig):
        raise TypeError("buildable_space must be a BuildableSpaceConfig")
    required = {"preprocessing", "floor_plan_solver", "post_processing",
                "floor_plan_scoring", "generation_policy"}
    missing = required - document.keys()
    if missing:
        raise ValueError("configuration document is missing: " + ", ".join(sorted(missing)))
    if "generation_policy" not in document:
        raise ValueError("configuration document is missing generation_policy")
    compiled = compiled_generation_document(document)
    policy = document["generation_policy"]
    from .candidate_scoring.defaults import (
        create_default_config as default_candidate_scoring,
    )
    from .candidate_search.config import CandidateSearchConfig
    from .floor_plan_quantities.config import FloorPlanQuantitiesConfig
    from .floor_plan_ventilation.config import (
        PhysicalMetricsConfig,
        PressureSolverConfig,
        VentilationConfig,
    )
    from .geometry_analysis.wall_config import WallAnalysisConfig

    config = FpgCoreConfig(
        schema_version=2,
        project_units_per_meter=document.get("project_units_per_meter", 10),
        buildable_space=buildable_space,
        preprocessing=decode_preprocessing_config(compiled["preprocessing"]),
        candidate_search=decode_dataclass(CandidateSearchConfig, document.get("candidate_search", {})),
        candidate_scoring=default_candidate_scoring(),
        floor_plan_solver=decode_solver_profiles(compiled["floor_plan_solver"]),
        post_processing=decode_post_processing_profile(document["post_processing"]),
        openings=decode_opening_config(policy["opening_generation"]),
        floor_plan_scoring=decode_floor_plan_scoring(document["floor_plan_scoring"]),
        floor_plan_quantities=decode_dataclass(
            FloorPlanQuantitiesConfig, document.get("floor_plan_quantities", {})
        ),
        ventilation=decode_dataclass(
            VentilationConfig,
            {"project_units_per_meter": document.get("project_units_per_meter", 10)},
        ),
        ventilation_solver=decode_dataclass(PressureSolverConfig, {}),
        ventilation_metrics=decode_dataclass(PhysicalMetricsConfig, {}),
        wall_analysis=decode_dataclass(
            WallAnalysisConfig,
            {"coordinate_scale": document.get("project_units_per_meter", 10)},
        ),
    )
    validate_fpg_core_config(config)
    return config


def configuration_to_document(value: object) -> Any:
    """Convert supported typed configuration values to JSON-compatible values."""
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: configuration_to_document(getattr(value, item.name))
                for item in fields(value) if item.init}
    if isinstance(value, Mapping):
        return {str(configuration_to_document(key)): configuration_to_document(item)
                for key, item in value.items()}
    if isinstance(value, (tuple, list, set, frozenset)):
        return [configuration_to_document(item) for item in value]
    if value is None or type(value) in (bool, int, str):
        return value
    if type(value) is float and isfinite(value):
        return value
    raise TypeError(f"Unsupported configuration value: {type(value).__name__}")
