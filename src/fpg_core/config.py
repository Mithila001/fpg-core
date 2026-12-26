"""Package-wide configuration aggregation and cross-feature validation.

Feature-only settings remain in each feature's own ``config.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .candidate_circulation.config import CandidateCirculationConfig
from .candidate_scoring.config import ScoringConfig as CandidateScoringConfig
from .candidate_search.config import CandidateSearchConfig
from .domain import SetbackProfile, UsableLandConstraints, ValidationLimits
from .exceptions import InvalidConfigurationError
from .floor_plan_openings.profiles import OpeningGenerationProfile
from .floor_plan_post_processing.config import FloorPlanPostProcessingConfig
from .floor_plan_preprocessing.config import PreprocessingConfig
from .floor_plan_quantities.config import FloorPlanQuantitiesConfig
from .floor_plan_scoring.config import ScoringProfile as FloorPlanScoringConfig
from .floor_plan_solver.profiles import ProfileCatalog
from .floor_plan_ventilation.config import (
    PhysicalMetricsConfig,
    PressureSolverConfig,
    VentilationConfig,
)
from .geometry_analysis.wall_config import WallAnalysisConfig

__all__ = [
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
    "validate_fpg_core_config",
]


class FpgCoreConfigError(InvalidConfigurationError, ValueError):
    pass


@dataclass(frozen=True, slots=True)
class BuildableSpaceConfig:
    active_profile: SetbackProfile
    usable_land_constraints: UsableLandConstraints
    validation_limits: ValidationLimits


@dataclass(frozen=True, slots=True)
class FpgCoreConfig:
    schema_version: int
    project_units_per_meter: int
    buildable_space: BuildableSpaceConfig
    preprocessing: PreprocessingConfig
    candidate_search: CandidateSearchConfig
    candidate_scoring: CandidateScoringConfig
    floor_plan_solver: ProfileCatalog
    post_processing: FloorPlanPostProcessingConfig
    openings: OpeningGenerationProfile
    floor_plan_scoring: FloorPlanScoringConfig
    candidate_circulation: CandidateCirculationConfig | None = None
    floor_plan_quantities: FloorPlanQuantitiesConfig = FloorPlanQuantitiesConfig()
    ventilation: VentilationConfig = VentilationConfig()
    ventilation_solver: PressureSolverConfig = PressureSolverConfig()
    ventilation_metrics: PhysicalMetricsConfig = PhysicalMetricsConfig()
    wall_analysis: WallAnalysisConfig = WallAnalysisConfig()


def create_default_fpg_core_config(
    buildable_space: BuildableSpaceConfig,
    *,
    candidate_circulation: CandidateCirculationConfig | None = None,
) -> FpgCoreConfig:
    """Construct the built-in aggregate around consumer-owned land policies."""
    from .candidate_scoring.defaults import create_default_config as candidate_scoring
    from .floor_plan_openings.profiles import decode_opening_config
    from .floor_plan_post_processing.profiles import decode_post_processing_profile
    from .floor_plan_preprocessing.config import default_preprocessing_config
    from .floor_plan_scoring.defaults import create_default_config as floor_scoring
    from .floor_plan_solver.profiles import build_default_profiles
    from .generation_defaults import default_generation_document

    document = default_generation_document()
    config = FpgCoreConfig(
        schema_version=2,
        project_units_per_meter=10,
        buildable_space=buildable_space,
        preprocessing=default_preprocessing_config(),
        candidate_search=CandidateSearchConfig(),
        candidate_scoring=candidate_scoring(),
        floor_plan_solver=build_default_profiles(),
        post_processing=decode_post_processing_profile(document["post_processing"]),
        openings=decode_opening_config(
            document["generation_policy"]["opening_generation"]
        ),
        floor_plan_scoring=floor_scoring(),
        candidate_circulation=candidate_circulation,
        ventilation=VentilationConfig(project_units_per_meter=10),
    )
    validate_fpg_core_config(config)
    return config


def _finite_positive(label: str, value: float) -> None:
    if isinstance(value, bool) or not math.isfinite(float(value)) or float(value) <= 0:
        raise FpgCoreConfigError(f"{label} must be positive and finite")


def _validate_preprocessing(config: PreprocessingConfig) -> None:
    rules = config.room_count_rules
    room_types = [rule.room_type for rule in rules]
    if len(room_types) != len(set(room_types)):
        raise FpgCoreConfigError("preprocessing room-count rules must be unique")
    for rule in rules:
        if rule.minimum < 0 or rule.maximum < rule.minimum:
            raise FpgCoreConfigError(
                f"invalid room-count rule for {rule.room_type.value}"
            )
    if not config.allowed_client_room_types:
        raise FpgCoreConfigError("at least one client room type must be configured")
    if not set(config.mandatory_room_types).issubset(set(room_types)):
        raise FpgCoreConfigError("mandatory room types require room-count rules")
    ratios = [rule.canonical_value for rule in config.supported_aspect_ratios]
    if not ratios or any(value <= 0 or not math.isfinite(value) for value in ratios):
        raise FpgCoreConfigError("aspect ratios must be positive and finite")
    if len(ratios) != len(set(ratios)):
        raise FpgCoreConfigError("aspect-ratio rules must be unambiguous")
    _finite_positive("hallway_area_buffer", config.hallway_area_buffer)
    _finite_positive("hallway_min_width", config.hallway_min_width)
    if config.hallway_min_width < 10:
        raise FpgCoreConfigError("hallway_min_width must be at least 10 project units")
    if (
        isinstance(config.max_aspect_residual_units, bool)
        or not math.isfinite(float(config.max_aspect_residual_units))
        or config.max_aspect_residual_units < 0
    ):
        raise FpgCoreConfigError(
            "max_aspect_residual_units must be finite and non-negative"
        )
    if config.floor_area_buffer < 0 or config.max_hallway_room_count < 0:
        raise FpgCoreConfigError("preprocessing buffers/counts are invalid")
    configured_sizes = {(item.room_type, item.size) for item in config.room_sizes}
    for item in config.room_sizes:
        values = (item.min_width, item.max_width, item.min_area, item.max_area)
        if any(value <= 0 or not math.isfinite(value) for value in values):
            raise FpgCoreConfigError("room-size values must be positive and finite")
        if item.min_width > item.max_width or item.min_area > item.max_area:
            raise FpgCoreConfigError("room-size ranges are invalid")
    for room_type in config.allowed_client_room_types:
        if (room_type, config.default_room_size) not in configured_sizes:
            raise FpgCoreConfigError(f"default room size missing for {room_type.value}")


def validate_fpg_core_config(config: FpgCoreConfig) -> None:
    # Validation registries are imported only when validation runs. This keeps
    # configuration and geometry imports lightweight while preserving full
    # cross-feature validation at the application boundary.
    from .candidate_scoring.defaults import (
        create_default_registry as candidate_registry,
    )
    from .candidate_scoring.validation import validate_scoring_config
    from .floor_plan_openings.constraints import OPENING_CONSTRAINT_IDS
    from .floor_plan_openings.registry import (
        create_default_registry as opening_registry,
    )
    from .floor_plan_post_processing.profiles import (
        create_default_registry as post_processing_registry,
    )
    from .floor_plan_post_processing.validation import (
        validate_config as validate_post_processing_config,
    )
    from .floor_plan_scoring.defaults import (
        create_default_registry as scoring_registry,
    )
    from .floor_plan_solver.constraints.defaults import (
        build_default_registry as solver_registry,
    )

    if not isinstance(config, FpgCoreConfig):
        raise FpgCoreConfigError("config must be an FpgCoreConfig")
    if config.schema_version != 2:
        raise FpgCoreConfigError("unsupported schema_version")
    if (
        isinstance(config.project_units_per_meter, bool)
        or not isinstance(config.project_units_per_meter, int)
        or config.project_units_per_meter <= 0
    ):
        raise FpgCoreConfigError("project_units_per_meter must be a positive integer")
    _validate_preprocessing(config.preprocessing)
    if config.candidate_circulation is not None and not isinstance(
        config.candidate_circulation, CandidateCirculationConfig
    ):
        raise FpgCoreConfigError("candidate_circulation must be a CandidateCirculationConfig")
    if not isinstance(config.floor_plan_quantities, FloorPlanQuantitiesConfig):
        raise FpgCoreConfigError("floor_plan_quantities must be a FloorPlanQuantitiesConfig")
    if not isinstance(config.ventilation, VentilationConfig):
        raise FpgCoreConfigError("ventilation must be a VentilationConfig")
    if not isinstance(config.ventilation_solver, PressureSolverConfig):
        raise FpgCoreConfigError("ventilation_solver must be a PressureSolverConfig")
    if not isinstance(config.ventilation_metrics, PhysicalMetricsConfig):
        raise FpgCoreConfigError("ventilation_metrics must be a PhysicalMetricsConfig")
    if not isinstance(config.wall_analysis, WallAnalysisConfig):
        raise FpgCoreConfigError("wall_analysis must be a WallAnalysisConfig")
    if config.ventilation.project_units_per_meter != config.project_units_per_meter:
        raise FpgCoreConfigError(
            "ventilation.project_units_per_meter must match project_units_per_meter"
        )
    if config.wall_analysis.coordinate_scale != config.project_units_per_meter:
        raise FpgCoreConfigError(
            "wall_analysis.coordinate_scale must match project_units_per_meter"
        )
    candidate_search = config.candidate_search
    if candidate_search.max_grid_node_count < 9:
        raise FpgCoreConfigError(
            "candidate_search.max_grid_node_count must be at least 9"
        )
    buildable = config.buildable_space
    if (
        buildable.usable_land_constraints.minimum_width <= 0
        or buildable.usable_land_constraints.minimum_length <= 0
        or buildable.usable_land_constraints.search_resolution <= 0
        or buildable.usable_land_constraints.maximum_sweep_lines <= 0
    ):
        raise FpgCoreConfigError("usable-land constraints must be positive")
    limits = buildable.validation_limits
    if (
        limits.minimum_vertex_count < 4
        or limits.maximum_vertex_count < limits.minimum_vertex_count
        or limits.maximum_absolute_coordinate <= 0
    ):
        raise FpgCoreConfigError("buildable-space validation limits are inconsistent")
    validate_scoring_config(config.candidate_scoring, candidate_registry())
    solver = solver_registry()
    for profile in (
        config.floor_plan_solver.initial,
        config.floor_plan_solver.refinement_a,
        config.floor_plan_solver.refinement_b,
    ):
        solver.validate_profile(profile)
    validate_post_processing_config(config.post_processing)
    processor_registry = post_processing_registry()
    seen: set[str] = set()
    for use in config.post_processing.processors:
        processor = processor_registry.resolve(use.processor_id)
        if not isinstance(use.config, processor.config_type):
            raise FpgCoreConfigError(
                f"processor {use.processor_id} has invalid configuration"
            )
        if any(key not in seen for key in processor.prerequisites):
            raise FpgCoreConfigError(
                f"processor {use.processor_id} has unsatisfied prerequisites"
            )
        seen.add(use.processor_id)
    openings = opening_registry()
    for feature_id in config.openings.enabled_features:
        openings.resolve(feature_id)
    unknown_opening_constraints = set(config.openings.enabled_constraints).difference(
        OPENING_CONSTRAINT_IDS
    )
    if unknown_opening_constraints:
        raise FpgCoreConfigError(
            "unknown opening constraint IDs: "
            + ", ".join(sorted(unknown_opening_constraints))
        )
    scoring = scoring_registry()
    group_keys = {group.key for group in config.floor_plan_scoring.groups}
    evaluator_keys: set[object] = set()
    for rule in config.floor_plan_scoring.evaluators:
        if rule.group_key not in group_keys:
            raise FpgCoreConfigError("floor-plan evaluator references unknown group")
        if rule.key in evaluator_keys:
            raise FpgCoreConfigError("duplicate floor-plan evaluator")
        evaluator_keys.add(rule.key)
        scoring.get(rule.key)
