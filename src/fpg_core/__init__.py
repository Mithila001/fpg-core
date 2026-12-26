"""Core algorithms and domain contracts for floor-plan generation.

Feature operations are exposed through each feature's ``api.py``. The root package
keeps imports lazy and limits itself to package metadata and selected package-wide
configuration conveniences.
"""

from __future__ import annotations

from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import (
        BuildableSpaceConfig,
        CandidateCirculationConfig,
        CandidateSearchConfig,
        FloorPlanQuantitiesConfig,
        FpgCoreConfig,
        FpgCoreConfigError,
        PhysicalMetricsConfig,
        PreprocessingConfig,
        PressureSolverConfig,
        VentilationConfig,
        WallAnalysisConfig,
        create_default_fpg_core_config,
        validate_fpg_core_config,
    )
    from .configuration_api import (
        configuration_to_document,
        decode_configuration_document,
        decode_fpg_core_config,
        decode_fpg_core_config_snapshot,
        default_fpg_core_config_document,
    )
    from .exceptions import (
        CoreError,
        ExecutionError,
        InvalidConfigurationError,
        InvalidInputError,
    )
    from .floor_plan_preprocessing.config import canonical_aspect_ratio
    from .generation_defaults import (
        compiled_generation_document,
        default_generation_document,
    )
    from .requirements import (
        available_requirement_presets,
        decode_requirement_document,
        requirement_document,
        requirement_preset,
    )

try:
    __version__ = version("fpg-core")
except PackageNotFoundError:  # Source checkout without an installed distribution.
    __version__ = "0.3.0"

_EXPORTS: dict[str, tuple[str, str]] = {
    "BuildableSpaceConfig": (".config", "BuildableSpaceConfig"),
    "CandidateCirculationConfig": (".config", "CandidateCirculationConfig"),
    "CandidateSearchConfig": (".config", "CandidateSearchConfig"),
    "FloorPlanQuantitiesConfig": (".config", "FloorPlanQuantitiesConfig"),
    "FpgCoreConfig": (".config", "FpgCoreConfig"),
    "FpgCoreConfigError": (".config", "FpgCoreConfigError"),
    "PhysicalMetricsConfig": (".config", "PhysicalMetricsConfig"),
    "PressureSolverConfig": (".config", "PressureSolverConfig"),
    "PreprocessingConfig": (".config", "PreprocessingConfig"),
    "VentilationConfig": (".config", "VentilationConfig"),
    "WallAnalysisConfig": (".config", "WallAnalysisConfig"),
    "create_default_fpg_core_config": (".config", "create_default_fpg_core_config"),
    "configuration_to_document": (".configuration_api", "configuration_to_document"),
    "decode_configuration_document": (".configuration_api", "decode_configuration_document"),
    "decode_fpg_core_config": (".configuration_api", "decode_fpg_core_config"),
    "decode_fpg_core_config_snapshot": (
        ".configuration_api", "decode_fpg_core_config_snapshot"
    ),
    "default_fpg_core_config_document": (
        ".configuration_api", "default_fpg_core_config_document"
    ),
    "CoreError": (".exceptions", "CoreError"),
    "ExecutionError": (".exceptions", "ExecutionError"),
    "InvalidConfigurationError": (".exceptions", "InvalidConfigurationError"),
    "InvalidInputError": (".exceptions", "InvalidInputError"),
    "validate_fpg_core_config": (".config", "validate_fpg_core_config"),
    "default_generation_document": (".generation_defaults", "default_generation_document"),
    "compiled_generation_document": (".generation_defaults", "compiled_generation_document"),
    "available_requirement_presets": (".requirements", "available_requirement_presets"),
    "decode_requirement_document": (".requirements", "decode_requirement_document"),
    "requirement_document": (".requirements", "requirement_document"),
    "requirement_preset": (".requirements", "requirement_preset"),
    "canonical_aspect_ratio": (
        ".floor_plan_preprocessing.config",
        "canonical_aspect_ratio",
    ),
}

__all__ = [
    "__version__",
    "BuildableSpaceConfig",
    "CandidateCirculationConfig",
    "CandidateSearchConfig",
    "FloorPlanQuantitiesConfig",
    "FpgCoreConfig",
    "FpgCoreConfigError",
    "PhysicalMetricsConfig",
    "PressureSolverConfig",
    "PreprocessingConfig",
    "VentilationConfig",
    "WallAnalysisConfig",
    "create_default_fpg_core_config",
    "configuration_to_document",
    "decode_configuration_document",
    "decode_fpg_core_config",
    "decode_fpg_core_config_snapshot",
    "default_fpg_core_config_document",
    "CoreError",
    "ExecutionError",
    "InvalidConfigurationError",
    "InvalidInputError",
    "validate_fpg_core_config",
    "canonical_aspect_ratio",
    "default_generation_document",
    "compiled_generation_document",
    "available_requirement_presets",
    "decode_requirement_document",
    "requirement_document",
    "requirement_preset",
]


def __getattr__(name: str) -> Any:
    try:
        module_name, attribute_name = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(name) from exc

    value = getattr(import_module(module_name, __name__), attribute_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
