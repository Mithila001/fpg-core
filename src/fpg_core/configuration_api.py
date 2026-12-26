"""Consumer-facing configuration document decoding and serialization."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from enum import Enum
from math import isfinite
from typing import Any, get_args, get_type_hints

from .candidate_circulation.config import CandidateCirculationConfig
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
    "decode_fpg_core_config_snapshot",
    "default_fpg_core_config_document",
    "configuration_to_document",
]


def decode_configuration_document(model: type, document: object) -> Any:
    """Decode a fully typed config dataclass; reject untyped ``Any`` fields.

    Feature settings stored as ``Any`` need their feature registry decoder to
    restore enum and settings types without changing meaning.
    """
    if model is FpgCoreConfig:
        return decode_fpg_core_config_snapshot(document)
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
    buildable_space: BuildableSpaceConfig | None = None,
) -> FpgCoreConfig:
    """Decode an authored generation document or a serialized aggregate snapshot.

    Authored generation documents require consumer-owned ``buildable_space`` and
    are compiled before construction. Serialized ``FpgCoreConfig`` snapshots
    already contain that policy and are decoded by the snapshot contract.
    """
    if not isinstance(document, Mapping):
        raise TypeError("configuration document must be an object")
    if any(not isinstance(key, str) for key in document):
        raise TypeError("Configuration object keys must be strings")
    if "schema_version" in document:
        if buildable_space is not None:
            raise TypeError("buildable_space is already part of a configuration snapshot")
        return decode_fpg_core_config_snapshot(document)
    if buildable_space is None:
        raise TypeError("authored generation documents require buildable_space")
    document = dict(document)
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


def default_fpg_core_config_document(
    buildable_space: BuildableSpaceConfig,
    *,
    candidate_circulation: CandidateCirculationConfig | None = None,
) -> dict[str, Any]:
    """Return a fresh, complete aggregate snapshot with effective defaults.

    This resolved snapshot includes consumer-supplied buildable-space policy.
    It is distinct from ``default_generation_document()``, which is the authored
    generation-stage document and retains compiler-derived values separately.
    """
    from .config import create_default_fpg_core_config

    return configuration_to_document(
        create_default_fpg_core_config(
            buildable_space, candidate_circulation=candidate_circulation
        )
    )


def decode_fpg_core_config_snapshot(document: object) -> FpgCoreConfig:
    """Reconstruct and validate a serialized complete aggregate snapshot."""
    if not isinstance(document, Mapping):
        raise TypeError("configuration snapshot must be an object")
    expected = {item.name for item in fields(FpgCoreConfig) if item.init}
    keys = set(document)
    if any(not isinstance(key, str) for key in keys):
        raise TypeError("Configuration object keys must be strings")
    unknown = keys - expected
    missing = expected - keys
    if unknown:
        raise ValueError("Unknown configuration snapshot fields: " + ", ".join(sorted(unknown)))
    if missing:
        raise ValueError("Configuration snapshot is missing: " + ", ".join(sorted(missing)))

    from .candidate_circulation.config import CandidateCirculationConfig
    from .candidate_scoring.defaults import (
        decode_scoring_config as decode_candidate_scoring,
    )
    from .candidate_search.config import CandidateSearchConfig
    from .floor_plan_quantities.config import FloorPlanQuantitiesConfig
    from .floor_plan_ventilation.config import (
        PhysicalMetricsConfig,
        PressureSolverConfig,
        VentilationConfig,
    )
    from .geometry_analysis.wall_config import WallAnalysisConfig

    if type(document["schema_version"]) is not int:
        raise TypeError("schema_version must be an integer")
    if type(document["project_units_per_meter"]) is not int:
        raise TypeError("project_units_per_meter must be an integer")
    candidate_circulation = document["candidate_circulation"]
    config = FpgCoreConfig(
        schema_version=document["schema_version"],
        project_units_per_meter=document["project_units_per_meter"],
        buildable_space=decode_dataclass(BuildableSpaceConfig, document["buildable_space"]),
        preprocessing=decode_preprocessing_config(document["preprocessing"]),
        candidate_search=decode_dataclass(CandidateSearchConfig, document["candidate_search"]),
        candidate_scoring=decode_candidate_scoring(document["candidate_scoring"]),
        floor_plan_solver=decode_solver_profiles(document["floor_plan_solver"]),
        post_processing=decode_post_processing_profile(document["post_processing"]),
        openings=decode_opening_config(document["openings"]),
        floor_plan_scoring=decode_floor_plan_scoring(document["floor_plan_scoring"]),
        candidate_circulation=(
            None if candidate_circulation is None else
            decode_dataclass(CandidateCirculationConfig, candidate_circulation)
        ),
        floor_plan_quantities=decode_dataclass(
            FloorPlanQuantitiesConfig, document["floor_plan_quantities"]
        ),
        ventilation=decode_dataclass(VentilationConfig, document["ventilation"]),
        ventilation_solver=decode_dataclass(
            PressureSolverConfig, document["ventilation_solver"]
        ),
        ventilation_metrics=decode_dataclass(
            PhysicalMetricsConfig, document["ventilation_metrics"]
        ),
        wall_analysis=decode_dataclass(WallAnalysisConfig, document["wall_analysis"]),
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
