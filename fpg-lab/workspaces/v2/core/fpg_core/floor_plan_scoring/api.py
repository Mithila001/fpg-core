"""Public API for completed floor-plan scoring."""

from __future__ import annotations

from time import perf_counter

from ..domain import (
    ExecutionMetadata,
    FeatureExecution,
    FloorPlan,
    FloorPlanGenerationSpec,
)
from .config import (
    EvaluatorRule,
    FloorPlanScoringConfig,
    ScoringGroupRule,
    ScoringProfile,
)
from .context import ScoringContext, ScoringContextFactory
from .contracts import (
    EvaluatorDiagnostic,
    FloorPlanScoringDetails,
    FloorPlanScoringExecution,
    FloorPlanScoringRequest,
)
from .defaults import (
    DEFAULT_FLOOR_PLAN_SCORING_CONFIG,
    DEFAULT_SCORING_PROFILE,
    create_default_config,
    create_default_profile,
    create_default_registry,
    decode_scoring_config,
    official_generation_scoring,
)
from .evaluators import (
    BEDROOM_QUALITY_KEY,
    ENCLOSED_VOIDS_KEY,
    FLOOR_TRAFFIC_QUALITY_KEY,
    GEOMETRY_INTEGRITY_KEY,
    INWARD_RECESS_KEY,
    LIVING_ROOM_BALANCE_KEY,
    ROOM_RELATIONSHIP_QUALITY_KEY,
    ROOM_SIZE_CONSISTENCY_KEY,
    BedroomQualityEvaluator,
    BedroomQualitySettings,
    EnclosedVoidsEvaluator,
    EnclosedVoidsSettings,
    FloorPlanEvaluator,
    FloorTrafficQualityEvaluator,
    FloorTrafficQualitySettings,
    FloorTrafficRule,
    GeometryIntegrityEvaluator,
    GeometryIntegritySettings,
    InwardRecessEvaluator,
    InwardRecessSettings,
    InwardRecessVisualizationData,
    LivingRoomBalanceEvaluator,
    LivingRoomBalanceSettings,
    RecessRoomBoundary,
    RecessSectionVisualization,
    RecessVisualization,
    RoomAreaAggregation,
    RoomClusteringRule,
    RoomProximityRule,
    RoomRelationshipQualityEvaluator,
    RoomRelationshipQualitySettings,
    RoomSizeConsistencyEvaluator,
    RoomSizeConsistencySettings,
    RoomSizeRelationRule,
    RoomTypeConsistencyRule,
)
from .evaluators.architectural import (
    ARCHITECTURAL_RELATIONSHIP_KEY,
    ARCHITECTURAL_TRAFFIC_KEY,
    EXTERIOR_SHAPE_QUALITY_KEY,
    LIVING_SPACE_QUALITY_KEY,
    ROOM_SIZE_QUALITY_KEY,
    ArchitecturalRelationshipEvaluator,
    ArchitecturalRelationshipSettings,
    ArchitecturalTrafficEvaluator,
    ArchitecturalTrafficSettings,
    ExteriorShapeQualityEvaluator,
    ExteriorShapeQualitySettings,
    LivingSpaceQualityEvaluator,
    LivingSpaceQualitySettings,
    RoomSizeQualityEvaluator,
    RoomSizeQualitySettings,
)
from .evaluators.natural_ventilation import (
    DEFAULT_NATURAL_VENTILATION_SETTINGS,
    DEFAULT_VENTILATION_ROOM_RULES,
    NATURAL_VENTILATION_KEY,
    DirectionalRoomVentilationScore,
    NaturalVentilationEvaluation,
    NaturalVentilationEvaluator,
    NaturalVentilationEvaluatorSettings,
    NaturalVentilationScoringConfig,
    RoomVentilationEvaluation,
    VentilationEvaluationStatus,
    VentilationRoomRule,
    score_natural_ventilation_analysis,
)
from .evaluators.private_zone_quality import (
    PRIVATE_ZONE_QUALITY_KEY,
    PrivateZoneQualityEvaluator,
    PrivateZoneQualitySettings,
)
from .evaluators.room_placement import (
    EXTERIOR_EXPOSURE_COMPLIANCE_KEY,
    ROOM_PLACEMENT_QUALITY_KEY,
    ExteriorExposureComplianceEvaluator,
    ExteriorExposureComplianceSettings,
    RoomPlacementQualityEvaluator,
    RoomPlacementQualitySettings,
)
from .manager import FloorPlanScoreManager
from .registry import EvaluatorRegistry
from .exceptions import (
    EvaluatorContractError,
    EvaluatorExecutionError,
    EvaluatorRegistrationError,
    FloorPlanScoringError,
    ScoringConfigurationError,
    ScoringInputError,
)
from .types import (
    AESTHETIC_GROUP,
    CRITICAL_GROUP,
    EXTRA_GROUP,
    FUNCTIONAL_GROUP,
    EvaluationStatus,
    EvaluatorExecutionResult,
    EvaluatorScoreSummary,
    EvaluatorKey,
    EvaluatorResult,
    FindingSeverity,
    FloorPlanScoringResult,
    GroupKey,
    GroupStatus,
    ScoreFinding,
    ScoreMetric,
    ScoringGroupResult,
)
from .validation import validate_config


def score_floor_plan(
    scoring_input: FloorPlanScoringRequest,
    *,
    config: FloorPlanScoringConfig,
    registry: EvaluatorRegistry | None = None,
    include_details: bool = False,
) -> FloorPlanScoringExecution:
    """Score one completed floor plan without application-layer orchestration."""

    if not isinstance(scoring_input, FloorPlanScoringRequest):
        raise ScoringInputError("scoring_input must be a FloorPlanScoringRequest instance.")
    if not isinstance(config, FloorPlanScoringConfig):
        raise ScoringConfigurationError("config must be a FloorPlanScoringConfig instance.")
    if registry is not None and not isinstance(registry, EvaluatorRegistry):
        raise ScoringConfigurationError("registry must be an EvaluatorRegistry instance or None.")
    if not isinstance(include_details, bool):
        raise ScoringInputError("include_details must be a boolean.")

    started_at = perf_counter()
    manager = FloorPlanScoreManager(
        registry=registry or create_default_registry(),
        config=config,
    )
    result, details = manager.score(
        scoring_input.floor_plan,
        scoring_input.specification,
        include_details=include_details,
    )
    return FeatureExecution(
        result=result,
        details=details,
        metadata=ExecutionMetadata(
            include_details=include_details,
            duration_seconds=perf_counter() - started_at,
        ),
    )


def validate_scoring_input(
    floor_plan: FloorPlan, specification: FloorPlanGenerationSpec
) -> None:
    """Validate the scoring input contract without requiring passing geometry."""
    ScoringContextFactory().build(
        floor_plan, specification, include_details=False
    )


def validate_scoring_config(config: FloorPlanScoringConfig) -> None:
    """Validate group and evaluator rules against the built-in registry."""
    if not isinstance(config, FloorPlanScoringConfig):
        raise ScoringConfigurationError("config must be a FloorPlanScoringConfig instance.")
    validate_config(config, create_default_registry())


def diagnose_skipped_evaluators(
    scoring_input: FloorPlanScoringRequest,
    official: FloorPlanScoringExecution,
    *,
    config: FloorPlanScoringConfig,
    registry: EvaluatorRegistry | None = None,
) -> tuple[EvaluatorDiagnostic, ...]:
    """Independently run gated evaluators from the matching official execution with details requested."""
    if not isinstance(scoring_input, FloorPlanScoringRequest):
        raise ScoringInputError("scoring_input must be a FloorPlanScoringRequest instance.")
    if (
        not isinstance(official, FeatureExecution)
        or not isinstance(official.result, FloorPlanScoringResult)
        or (official.details is not None and not isinstance(official.details, FloorPlanScoringDetails))
    ):
        raise ScoringInputError("official must be a FloorPlanScoringExecution instance.")
    if not isinstance(config, FloorPlanScoringConfig):
        raise ScoringConfigurationError("config must be a FloorPlanScoringConfig instance.")
    if registry is not None and not isinstance(registry, EvaluatorRegistry):
        raise ScoringConfigurationError("registry must be an EvaluatorRegistry instance or None.")
    if not official.metadata.include_details or official.details is None:
        raise ScoringInputError(
            "Diagnostics require the official execution with details requested for this input."
        )
    if official.result.passed_critical:
        return ()
    skipped = {
        item.evaluator_key
        for item in official.details.evaluator_results
        if item.status is EvaluationStatus.SKIPPED
        and any(f.code == "SKIPPED_AFTER_CRITICAL_FAILURE" for f in item.findings)
    }
    manager = FloorPlanScoreManager(
        registry or create_default_registry(), config
    )
    return manager.diagnose(
        scoring_input.floor_plan, scoring_input.specification, skipped
    )


__all__ = [
    "EXTERIOR_EXPOSURE_COMPLIANCE_KEY",
    "ROOM_PLACEMENT_QUALITY_KEY",
    "ExteriorExposureComplianceEvaluator",
    "ExteriorExposureComplianceSettings",
    "RoomPlacementQualityEvaluator",
    "RoomPlacementQualitySettings",
    "PRIVATE_ZONE_QUALITY_KEY",
    "PrivateZoneQualityEvaluator",
    "PrivateZoneQualitySettings",
    "ARCHITECTURAL_RELATIONSHIP_KEY",
    "ARCHITECTURAL_TRAFFIC_KEY",
    "EXTERIOR_SHAPE_QUALITY_KEY",
    "LIVING_SPACE_QUALITY_KEY",
    "ROOM_SIZE_QUALITY_KEY",
    "ArchitecturalRelationshipEvaluator",
    "ArchitecturalRelationshipSettings",
    "ArchitecturalTrafficEvaluator",
    "ArchitecturalTrafficSettings",
    "ExteriorShapeQualityEvaluator",
    "ExteriorShapeQualitySettings",
    "LivingSpaceQualityEvaluator",
    "LivingSpaceQualitySettings",
    "RoomSizeQualityEvaluator",
    "RoomSizeQualitySettings",
    "FLOOR_TRAFFIC_QUALITY_KEY",
    "FloorTrafficQualityEvaluator",
    "FloorTrafficQualitySettings",
    "FloorTrafficRule",
    "AESTHETIC_GROUP",
    "BEDROOM_QUALITY_KEY",
    "CRITICAL_GROUP",
    "DEFAULT_FLOOR_PLAN_SCORING_CONFIG",
    "DEFAULT_SCORING_PROFILE",
    "ENCLOSED_VOIDS_KEY",
    "EXTRA_GROUP",
    "FUNCTIONAL_GROUP",
    "GEOMETRY_INTEGRITY_KEY",
    "INWARD_RECESS_KEY",
    "ROOM_RELATIONSHIP_QUALITY_KEY",
    "LIVING_ROOM_BALANCE_KEY",
    "NATURAL_VENTILATION_KEY",
    "ROOM_SIZE_CONSISTENCY_KEY",
    "BedroomQualityEvaluator",
    "BedroomQualitySettings",
    "EnclosedVoidsEvaluator",
    "EnclosedVoidsSettings",
    "EvaluatorDiagnostic",
    "EvaluatorContractError",
    "EvaluatorExecutionError",
    "EvaluatorRegistrationError",
    "EvaluationStatus",
    "EvaluatorExecutionResult",
    "EvaluatorScoreSummary",
    "EvaluatorKey",
    "EvaluatorRegistry",
    "EvaluatorResult",
    "EvaluatorRule",
    "FindingSeverity",
    "FloorPlanEvaluator",
    "FloorPlanScoringConfig",
    "FloorPlanScoringError",
    "FloorPlanScoringDetails",
    "FloorPlanScoringExecution",
    "FloorPlanScoringRequest",
    "FloorPlanScoringResult",
    "GeometryIntegrityEvaluator",
    "GeometryIntegritySettings",
    "GroupKey",
    "GroupStatus",
    "InwardRecessEvaluator",
    "InwardRecessSettings",
    "InwardRecessVisualizationData",
    "RecessRoomBoundary",
    "RecessSectionVisualization",
    "RecessVisualization",
    "RoomRelationshipQualityEvaluator",
    "RoomClusteringRule",
    "RoomProximityRule",
    "RoomRelationshipQualitySettings",
    "LivingRoomBalanceEvaluator",
    "LivingRoomBalanceSettings",
    "DEFAULT_NATURAL_VENTILATION_SETTINGS",
    "DEFAULT_VENTILATION_ROOM_RULES",
    "DirectionalRoomVentilationScore",
    "NaturalVentilationEvaluation",
    "NaturalVentilationEvaluator",
    "NaturalVentilationEvaluatorSettings",
    "NaturalVentilationScoringConfig",
    "RoomVentilationEvaluation",
    "VentilationEvaluationStatus",
    "VentilationRoomRule",
    "score_natural_ventilation_analysis",
    "RoomAreaAggregation",
    "RoomSizeConsistencyEvaluator",
    "RoomSizeConsistencySettings",
    "RoomSizeRelationRule",
    "RoomTypeConsistencyRule",
    "ScoreFinding",
    "ScoreMetric",
    "ScoringContext",
    "ScoringGroupResult",
    "ScoringGroupRule",
    "ScoringProfile",
    "create_default_config",
    "create_default_profile",
    "create_default_registry",
    "decode_scoring_config",
    "official_generation_scoring",
    "diagnose_skipped_evaluators",
    "score_floor_plan",
    "ScoringConfigurationError",
    "ScoringInputError",
    "validate_scoring_config",
    "validate_scoring_input",
]
