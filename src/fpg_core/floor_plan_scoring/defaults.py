from __future__ import annotations

from dataclasses import replace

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
from .registry import EvaluatorRegistry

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


def decode_scoring_config(document) -> FloorPlanScoringConfig:
    from pydantic import TypeAdapter

    from .types import EvaluatorKey, GroupKey

    registry = create_default_registry()
    evaluators = []
    for item in document["evaluators"]:
        options = dict(item)
        key = item["key"]
        options["key"] = EvaluatorKey(key)
        options["group_key"] = GroupKey(item["group_key"])
        if registry.contains(options["key"]):
            settings_type = registry.get(options["key"]).settings_type
            options["settings"] = TypeAdapter(settings_type).validate_python(item["settings"])
        evaluators.append(EvaluatorRule(**options))
    return FloorPlanScoringConfig(
        groups=tuple(ScoringGroupRule(**{**item, "key": GroupKey(item["key"])})
                     for item in document["groups"]),
        evaluators=tuple(evaluators),
        critical_gates_only=document.get("critical_gates_only", False),
    )


def official_generation_scoring(config: FloorPlanScoringConfig) -> FloorPlanScoringConfig:
    """Keep supplemental circulation and privacy checks available for diagnosis."""
    supplemental = {
        "floor_traffic_quality", "architectural_floor_traffic_quality", "private_zone_quality",
    }
    return replace(config, evaluators=tuple(
        replace(rule, enabled=False) if rule.key in supplemental else rule
        for rule in config.evaluators
    ))


DEFAULT_FLOOR_PLAN_SCORING_CONFIG = official_generation_scoring(
    decode_scoring_config(default_generation_document()["floor_plan_scoring"])
)


# Compatibility constant retained for existing consumers.
DEFAULT_SCORING_PROFILE = DEFAULT_FLOOR_PLAN_SCORING_CONFIG


def create_default_config() -> FloorPlanScoringConfig:
    return DEFAULT_FLOOR_PLAN_SCORING_CONFIG


def create_default_profile() -> ScoringProfile:
    """Compatibility alias for create_default_config()."""

    return DEFAULT_FLOOR_PLAN_SCORING_CONFIG
