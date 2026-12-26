from __future__ import annotations

from collections.abc import Mapping
from math import isfinite

from ..config_decode import decode_dataclass
from ..domain import LandSide, RoomType
from .config import (
    EvaluatorRule,
    ExteriorClearanceRule,
    ScoringConfig,
    ZoneSuitabilityConfig,
)
from .evaluators import (
    CIRCULATION_QUALITY_KEY,
    EXTERIOR_CLEARANCE_KEY,
    FUNCTIONAL_GROUP_PURITY_KEY,
    SPATIAL_DISTRIBUTION_KEY,
    SPATIAL_OCCUPANCY_KEY,
    ZONE_SUITABILITY_KEY,
    CirculationQualityEvaluator,
    ExteriorClearanceEvaluator,
    FunctionalGroupPurityEvaluator,
    SpatialDistributionEvaluator,
    SpatialOccupancyEvaluator,
    ZoneSuitabilityEvaluator,
)
from .exceptions import ScoringConfigurationError
from .registry import EvaluatorRegistry
from .types import EvaluatorCategory, EvaluatorKey


def create_default_registry() -> EvaluatorRegistry:
    return EvaluatorRegistry(
        (
            ZoneSuitabilityEvaluator(),
            ExteriorClearanceEvaluator(),
            CirculationQualityEvaluator(),
            FunctionalGroupPurityEvaluator(),
            SpatialDistributionEvaluator(),
            SpatialOccupancyEvaluator(),
        )
    )


def create_default_config(
    *,
    zone_suitability_config: ZoneSuitabilityConfig | None = None,
) -> ScoringConfig:
    """Create baseline scoring rules with optional caller-defined zone rules."""
    zone_config = zone_suitability_config or ZoneSuitabilityConfig()
    return ScoringConfig(
        evaluator_rules=(
            EvaluatorRule(
                key=ZONE_SUITABILITY_KEY,
                category=EvaluatorCategory.QUALITY,
                weight=1.0,
                order=10,
                settings={"zone_config": zone_config},
            ),
            EvaluatorRule(
                key=EXTERIOR_CLEARANCE_KEY,
                category=EvaluatorCategory.QUALITY,
                weight=1.0,
                order=20,
                settings={
                    "rules": (
                        ExteriorClearanceRule(
                            room_types=(RoomType.VERANDA,),
                            required_clear_room_count=1,
                            clearance_width=20.0,
                            direction=LandSide.FRONT,
                        ),
                        ExteriorClearanceRule(
                            room_types=(RoomType.GARAGE,),
                            required_clear_room_count=1,
                            clearance_width=20.0,
                            direction=LandSide.FRONT,
                        ),
                        ExteriorClearanceRule(
                            room_types=(RoomType.KITCHEN, RoomType.HALLWAY),
                            required_clear_room_count=1,
                            clearance_width=20.0,
                            direction=LandSide.BACK,
                        ),
                    )
                },
            ),
            EvaluatorRule(
                key=CIRCULATION_QUALITY_KEY,
                category=EvaluatorCategory.QUALITY,
                weight=1.0,
                order=30,
            ),
            EvaluatorRule(
                key=FUNCTIONAL_GROUP_PURITY_KEY,
                category=EvaluatorCategory.QUALITY,
                weight=1.0,
                order=50,
            ),
            EvaluatorRule(
                key=SPATIAL_DISTRIBUTION_KEY,
                category=EvaluatorCategory.QUALITY,
                enabled=False,
                weight=1.0,
                order=40,
            ),
            EvaluatorRule(
                key=SPATIAL_OCCUPANCY_KEY,
                category=EvaluatorCategory.QUALITY,
                weight=1.0,
                order=40,
            ),
        )
    )


def decode_scoring_config(document: object) -> ScoringConfig:
    """Decode a portable candidate-scoring configuration with registry types."""
    if not isinstance(document, Mapping):
        raise ScoringConfigurationError("Candidate scoring config must be an object")
    allowed = {"evaluator_rules", "fail_fast_on_critical_failure"}
    if document.keys() - allowed:
        raise ScoringConfigurationError("Candidate scoring config has unknown fields")
    raw_rules = document.get("evaluator_rules")
    if not isinstance(raw_rules, (list, tuple)):
        raise ScoringConfigurationError("evaluator_rules must be an array")
    fail_fast = document.get("fail_fast_on_critical_failure", True)
    if type(fail_fast) is not bool:
        raise ScoringConfigurationError("fail_fast_on_critical_failure must be a boolean")
    registry = create_default_registry()
    rules = []
    for index, raw in enumerate(raw_rules):
        if not isinstance(raw, Mapping):
            raise ScoringConfigurationError(f"evaluator_rules[{index}] must be an object")
        unknown = raw.keys() - {
            "key", "category", "enabled", "order", "weight", "minimum_score", "settings"
        }
        if unknown:
            raise ScoringConfigurationError(
                f"evaluator_rules[{index}] has unknown fields: {', '.join(sorted(unknown))}"
            )
        try:
            key = EvaluatorKey(raw["key"])
            category = EvaluatorCategory(raw["category"])
            registry.get(key)
        except (KeyError, TypeError, ValueError) as exc:
            raise ScoringConfigurationError(
                f"evaluator_rules[{index}] has an invalid or unsupported evaluator"
            ) from exc
        settings = raw.get("settings", {})
        if not isinstance(settings, Mapping) or any(
            not isinstance(name, str) for name in settings
        ):
            raise ScoringConfigurationError(
                f"evaluator_rules[{index}].settings must be an object with string keys"
            )
        settings = dict(settings)
        if key == ZONE_SUITABILITY_KEY and "zone_config" in settings:
            settings["zone_config"] = decode_dataclass(
                ZoneSuitabilityConfig, settings["zone_config"]
            )
        elif key == EXTERIOR_CLEARANCE_KEY and "rules" in settings:
            if not isinstance(settings["rules"], (list, tuple)):
                raise ScoringConfigurationError(
                    f"evaluator_rules[{index}].settings.rules must be an array"
                )
            settings["rules"] = tuple(
                decode_dataclass(ExteriorClearanceRule, rule)
                for rule in settings["rules"]
            )
        else:
            _validate_portable_settings(settings)
        try:
            rules.append(
                EvaluatorRule(
                    key=key,
                    category=category,
                    enabled=raw.get("enabled", True),
                    order=raw.get("order", 0),
                    weight=raw.get("weight", 1.0),
                    minimum_score=raw.get("minimum_score"),
                    settings=settings,
                )
            )
        except (TypeError, ValueError) as exc:
            raise ScoringConfigurationError(
                f"evaluator_rules[{index}] is invalid: {exc}"
            ) from exc
    config = ScoringConfig(
        evaluator_rules=tuple(rules),
        fail_fast_on_critical_failure=fail_fast,
    )
    from .validation import validate_scoring_config

    validate_scoring_config(config, registry)
    return config


def _validate_portable_settings(value: object) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float:
        if not isfinite(value):
            raise ScoringConfigurationError("Configuration numbers must be finite")
        return
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise ScoringConfigurationError("Configuration object keys must be strings")
        for item in value.values():
            _validate_portable_settings(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _validate_portable_settings(item)
        return
    raise ScoringConfigurationError(
        f"Unsupported candidate scoring setting: {type(value).__name__}"
    )
