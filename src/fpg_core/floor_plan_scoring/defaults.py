from __future__ import annotations

from collections.abc import Mapping

from ..config_decode import decode_dataclass, validate_portable_settings
from ..generation_defaults import default_generation_document
from .config import (
    EvaluatorRule,
    FloorPlanScoringConfig,
    ScoringGroupRule,
    ScoringProfile,
)
from .evaluators import (
    BedroomQualityEvaluator,
    EnclosedVoidsEvaluator,
    FloorTrafficQualityEvaluator,
    GeometryIntegrityEvaluator,
    InwardRecessEvaluator,
    LivingRoomBalanceEvaluator,
    NaturalVentilationEvaluator,
    RoomRelationshipQualityEvaluator,
    RoomSizeConsistencyEvaluator,
)
from .evaluators.architectural import (
    ArchitecturalRelationshipEvaluator,
    ArchitecturalTrafficEvaluator,
    ExteriorShapeQualityEvaluator,
    LivingSpaceQualityEvaluator,
    RoomSizeQualityEvaluator,
)
from .evaluators.private_zone_quality import PrivateZoneQualityEvaluator
from .evaluators.room_placement import (
    ExteriorExposureComplianceEvaluator,
    RoomPlacementQualityEvaluator,
)
from .exceptions import ScoringConfigurationError
from .registry import EvaluatorRegistry
from .validation import validate_config

DEFAULT_GEOMETRY_TOLERANCE = 1e-6


def create_default_registry() -> EvaluatorRegistry:
    return EvaluatorRegistry(
        (
            GeometryIntegrityEvaluator(),
            EnclosedVoidsEvaluator(),
            InwardRecessEvaluator(),
            LivingRoomBalanceEvaluator(),
            BedroomQualityEvaluator(),
            RoomSizeConsistencyEvaluator(),
            RoomRelationshipQualityEvaluator(),
            FloorTrafficQualityEvaluator(),
            ExteriorShapeQualityEvaluator(),
            RoomSizeQualityEvaluator(),
            ArchitecturalRelationshipEvaluator(),
            ArchitecturalTrafficEvaluator(),
            PrivateZoneQualityEvaluator(),
            ExteriorExposureComplianceEvaluator(),
            RoomPlacementQualityEvaluator(),
            LivingSpaceQualityEvaluator(),
            NaturalVentilationEvaluator(),
        )
    )


def decode_scoring_config(document: object) -> FloorPlanScoringConfig:
    from .types import EvaluatorKey, GroupKey

    if not isinstance(document, Mapping):
        raise ScoringConfigurationError("Floor-plan scoring config must be an object.")
    if document.keys() - {"groups", "evaluators", "critical_gates_only"}:
        raise ScoringConfigurationError("Floor-plan scoring config has unknown fields.")
    registry = create_default_registry()
    evaluators = []
    for item in document["evaluators"]:
        options = dict(item)
        key = item["key"]
        options["key"] = EvaluatorKey(key)
        options["group_key"] = GroupKey(item["group_key"])
        if registry.contains(options["key"]):
            settings_type = registry.get(options["key"]).settings_type
            options["settings"] = decode_dataclass(settings_type, item["settings"])
        else:
            validate_portable_settings(item["settings"])
        evaluators.append(EvaluatorRule(**options))
    config = FloorPlanScoringConfig(
        groups=tuple(ScoringGroupRule(**{**item, "key": GroupKey(item["key"])})
                     for item in document["groups"]),
        evaluators=tuple(evaluators),
        critical_gates_only=document.get("critical_gates_only", False),
    )
    validate_config(config, registry)
    return config


DEFAULT_FLOOR_PLAN_SCORING_CONFIG = decode_scoring_config(
    default_generation_document()["floor_plan_scoring"]
)


# Compatibility constant retained for existing consumers.
DEFAULT_SCORING_PROFILE = DEFAULT_FLOOR_PLAN_SCORING_CONFIG


def create_default_config() -> FloorPlanScoringConfig:
    return DEFAULT_FLOOR_PLAN_SCORING_CONFIG


def create_default_profile() -> ScoringProfile:
    """Compatibility alias for create_default_config()."""

    return DEFAULT_FLOOR_PLAN_SCORING_CONFIG
