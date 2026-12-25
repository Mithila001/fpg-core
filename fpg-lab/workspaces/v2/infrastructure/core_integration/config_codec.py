from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from fpg_lab.foundation.configuration import read_config
from infrastructure.settings import CORE_VERSION, DEFAULTS
from infrastructure.core_integration.config_models import (
    FloorPlanScoringDocument,
    SystemConfigurationDocument,
)


class CoreConfigurationError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ResolvedSystemConfiguration:
    document: SystemConfigurationDocument
    buildable_space: Any
    preprocessing: Any | None
    candidate_search: Any | None
    candidate_circulation: Any | None
    candidate_scoring: Any | None
    floor_plan_solver: Any | None
    post_processing: Any | None
    openings: Any | None
    floor_plan_scoring: Any | None


@dataclass(frozen=True, slots=True)
class ValidatedCoreConfiguration:
    config: ResolvedSystemConfiguration
    payload: dict[str, Any]
    config_hash: str
    fpg_core_version: str


FLOW_REQUIRED_SECTIONS = {
    "t01a": ("preprocessing", "candidate_search", "candidate_circulation", "candidate_scoring"),
    "t02a": ("preprocessing",),
    "ma1": ("preprocessing", "floor_plan_solver", "post_processing", "floor_plan_scoring"),
    "p03a": ("preprocessing", "floor_plan_solver", "post_processing", "floor_plan_scoring"),
}
COMPLETE_SECTIONS = (
    "buildable_space",
    "openings",
    "candidate_search",
    "candidate_circulation",
    "candidate_scoring",
    *dict.fromkeys(section for sections in FLOW_REQUIRED_SECTIONS.values() for section in sections),
)


class CoreConfigCodec:
    """Map Lab-owned JSON profiles to documented public fpg-core contracts."""

    @property
    def fpg_core_version(self) -> str:
        return CORE_VERSION

    def validate_payload(self, payload: Mapping[str, Any]) -> ValidatedCoreConfiguration:
        return self._validate(payload, COMPLETE_SECTIONS, full=True)

    def validate_for_flow(
        self, payload: Mapping[str, Any], flow_type: str
    ) -> ValidatedCoreConfiguration:
        if flow_type not in FLOW_REQUIRED_SECTIONS:
            raise CoreConfigurationError(f"Unknown experiment flow {flow_type!r}")
        return self._validate(payload, FLOW_REQUIRED_SECTIONS[flow_type], flow=flow_type)

    def _validate(self, payload, required, *, full=False, flow=None):
        if not isinstance(payload, Mapping):
            raise CoreConfigurationError("configuration_data must be a JSON object")
        if type(payload.get("schema_version")) is not int or payload["schema_version"] != 9:
            raise CoreConfigurationError("schema_version: expected Lab configuration version 9")
        missing = [name for name in required if payload.get(name) is None]
        if missing:
            raise CoreConfigurationError(f"Missing configuration sections: {', '.join(missing)}")
        try:
            if full:
                document_data = {key: value for key, value in payload.items() if key != "experiments"}
            else:
                document_data = {
                    key: payload[key]
                    for key in ("schema_version", "project_units_per_meter", *required)
                }
            document = SystemConfigurationDocument.model_validate(document_data)
            resolved = self._build_resolved_config(document)
            if flow == "p03a" and resolved.floor_plan_scoring is not None:
                from fpg_core.floor_plan_scoring import official_generation_scoring

                resolved = replace(resolved, floor_plan_scoring=official_generation_scoring(resolved.floor_plan_scoring))
            if full:
                self._validate_resolved_config(resolved)
            if not full and resolved.candidate_scoring is not None:
                from fpg_core.candidate_scoring import (
                    create_default_registry,
                    validate_scoring_config,
                )

                validate_scoring_config(
                    resolved.candidate_scoring, create_default_registry()
                )
            if not full and resolved.floor_plan_scoring is not None:
                from fpg_core.floor_plan_scoring import validate_scoring_config

                validate_scoring_config(resolved.floor_plan_scoring)
        except ValidationError as exc:
            raise CoreConfigurationError(
                "The system-configuration JSON is invalid: " + self._format_validation_error(exc)
            ) from exc
        except CoreConfigurationError:
            raise
        except Exception as exc:
            raise CoreConfigurationError(
                f"fpg-core rejected the mapped configuration: {exc}"
            ) from exc
        normalized = document.model_dump(mode="json")
        # Keep profile payloads stable when the source omits the opt-in
        # quality policy.
        scoring_document = document_data.get("floor_plan_scoring")
        if isinstance(scoring_document, Mapping) and "critical_gates_only" not in scoring_document:
            normalized["floor_plan_scoring"].pop("critical_gates_only", None)
        if not full:
            normalized = {key: normalized[key] for key in document_data}
        return ValidatedCoreConfiguration(
            config=resolved,
            payload=normalized,
            config_hash=self.hash_payload(normalized),
            fpg_core_version=self.fpg_core_version,
        )

    def decode_floor_scoring(self, payload: Mapping[str, Any]) -> Any:
        from fpg_core.floor_plan_scoring import validate_scoring_config

        config = self.build_floor_scoring(FloorPlanScoringDocument.model_validate(payload))
        assert config is not None
        validate_scoring_config(config)
        return config

    def decode(self, payload: Mapping[str, Any]) -> ResolvedSystemConfiguration:
        return self.validate_payload(payload).config

    def decode_for_flow(
        self, payload: Mapping[str, Any], flow_type: str
    ) -> ResolvedSystemConfiguration:
        return self.validate_for_flow(payload, flow_type).config

    def validate_file(self, path: Path) -> ValidatedCoreConfiguration:
        if not path.exists():
            raise CoreConfigurationError(f"Configuration file was not found: {path}")
        try:
            document = read_config(path)
        except (OSError, ValueError) as exc:
            raise CoreConfigurationError(
                f"Configuration file could not be read: {path}: {exc}"
            ) from exc
        payload = (
            document.get("configuration_data", document) if isinstance(document, dict) else document
        )
        if not isinstance(payload, Mapping):
            raise CoreConfigurationError("configuration_data must be a JSON object")
        return self.validate_payload(payload)

    def default_configuration(self) -> ValidatedCoreConfiguration:
        return self.validate_file(DEFAULTS / "system_configuration.default.toml")

    def configuration_schema(self) -> dict[str, Any]:
        return {
            "config_type": "infrastructure.core_integration.config_models.SystemConfigurationDocument",
            "fpg_core_version": self.fpg_core_version,
            "schema": SystemConfigurationDocument.model_json_schema(),
        }

    @staticmethod
    def hash_payload(payload: Mapping[str, Any]) -> str:
        canonical = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        return hashlib.sha256(canonical).hexdigest()

    def _build_resolved_config(
        self, document: SystemConfigurationDocument
    ) -> ResolvedSystemConfiguration:
        from fpg_core import BuildableSpaceConfig
        from fpg_core.domain import (
            LandSide,
            RoadType,
            SetbackCalculationMode,
            SetbackProfile,
            UsableLandConstraints,
            ValidationLimits,
        )

        source = document.buildable_space
        buildable = None
        if source is not None:
            setback = source.active_profile
            buildable = BuildableSpaceConfig(
                active_profile=SetbackProfile(
                    name=setback.name,
                    status=setback.status,
                    description=setback.description,
                    calculation_mode=SetbackCalculationMode(setback.calculation_mode),
                    base_setbacks={LandSide(k): v for k, v in setback.base_setbacks.items()},
                    road_adjustments={
                        RoadType(k): {LandSide(side): value for side, value in values.items()}
                        for k, values in setback.road_adjustments.items()
                    },
                ),
                usable_land_constraints=UsableLandConstraints(
                    **source.usable_land_constraints.model_dump()
                ),
                validation_limits=ValidationLimits(**source.validation_limits.model_dump()),
            )
        return ResolvedSystemConfiguration(
            document=document,
            buildable_space=buildable,
            preprocessing=self._build_preprocessing(document.preprocessing),
            candidate_search=self._build_candidate_search(document.candidate_search),
            candidate_circulation=self._build_circulation(document.candidate_circulation),
            candidate_scoring=self._build_candidate_scoring(document.candidate_scoring),
            floor_plan_solver=self._build_solver(document.floor_plan_solver),
            post_processing=self._build_post_processing(document.post_processing),
            openings=self._build_openings(document.openings),
            floor_plan_scoring=self.build_floor_scoring(document.floor_plan_scoring),
        )

    @staticmethod
    def _build_preprocessing(source: Any | None) -> Any | None:
        if source is None:
            return None
        from fpg_core.floor_plan_preprocessing import decode_preprocessing_config

        return decode_preprocessing_config(source.model_dump())

    @staticmethod
    def _build_candidate_search(source: Any | None) -> Any | None:
        if source is None:
            return None
        from fpg_core import CandidateSearchConfig

        return CandidateSearchConfig(
            trial_count=1,
            max_grid_node_count=source.max_grid_node_count,
            random_seed=source.random_seed,
        )

    @classmethod
    def _route_rules(cls, rules: Any) -> tuple[Any, ...]:
        from fpg_core.domain import (
            CirculationRouteRule,
            CirculationTrafficClass,
            DestinationSelection,
            RoomType,
        )

        return tuple(
            CirculationRouteRule(
                id=x.id,
                name=x.name,
                source_room_type=RoomType(x.source_room_type),
                destination_room_type=RoomType(x.destination_room_type),
                destination_selection=DestinationSelection(x.destination_selection),
                traffic_class=CirculationTrafficClass(x.traffic_class),
                allowed_transit_room_types=tuple(RoomType(v) for v in x.allowed_transit_room_types),
                required_transit_room_types=tuple(
                    RoomType(v) for v in x.required_transit_room_types
                ),
                importance_weight=x.importance_weight,
                allow_global_transit=x.allow_global_transit,
            )
            for x in rules
        )

    @classmethod
    def _build_circulation(cls, source: Any | None) -> Any | None:
        if source is None:
            return None
        from fpg_core.candidate_circulation import CandidateCirculationConfig, RoutingCostProfile
        from fpg_core.domain import RoomType

        return CandidateCirculationConfig(
            costs=RoutingCostProfile(**source.costs.model_dump()),
            route_rules=cls._route_rules(source.route_rules),
            always_traversable_room_types=tuple(
                RoomType(v) for v in source.always_traversable_room_types
            ),
            max_routing_passes=source.max_routing_passes,
        )

    @classmethod
    def _build_candidate_scoring(cls, source: Any | None) -> Any | None:
        if source is None:
            return None
        from fpg_core.candidate_scoring import (
            EvaluatorCategory,
            EvaluatorKey,
            EvaluatorRule,
            ExteriorClearanceRule,
            ScoringConfig,
            ZoneSuitabilityConfig,
        )
        from fpg_core.domain import LandSide, RoomType

        rules = []
        for item in source.evaluator_rules:
            settings: dict[str, Any]
            if item.key == "zone_suitability":
                settings = {
                    "zone_config": ZoneSuitabilityConfig(
                        zone_count_per_axis=item.settings.zone_count_per_axis,
                        falloff_multiplier=item.settings.falloff_multiplier,
                        valid_zones={
                            RoomType(k): tuple(v) for k, v in item.settings.valid_zones.items()
                        },
                    )
                }
            elif item.key == "exterior_clearance":
                settings = {
                    "rules": tuple(
                        ExteriorClearanceRule(
                            room_types=tuple(RoomType(v) for v in rule.room_types),
                            required_clear_room_count=rule.required_clear_room_count,
                            clearance_width=20.0,
                            direction=LandSide(rule.direction),
                        )
                        for rule in item.settings.rules
                    )
                }
            elif item.key == "spatial_occupancy":
                settings = {}
            else:
                settings = item.settings.model_dump()
            rules.append(
                EvaluatorRule(
                    key=EvaluatorKey(item.key),
                    category=EvaluatorCategory(item.category),
                    enabled=item.enabled,
                    order=item.order,
                    weight=item.weight,
                    minimum_score=item.minimum_score,
                    settings=settings,
                )
            )
        config = ScoringConfig(
            evaluator_rules=tuple(rules),
            fail_fast_on_critical_failure=source.fail_fast_on_critical_failure,
        )
        return config

    @staticmethod
    def _build_solver(source: Any | None) -> Any | None:
        if source is None:
            return None
        from fpg_core.floor_plan_solver import FloorPlanSolver, decode_solver_profiles

        profiles = decode_solver_profiles(source.model_dump())
        registry = FloorPlanSolver().registry
        for profile in (profiles.initial, profiles.refinement_a, profiles.refinement_b):
            registry.validate_config(profile)
        return profiles

    @staticmethod
    def _build_post_processing(source: Any | None) -> Any | None:
        if source is None:
            return None
        from fpg_core.floor_plan_post_processing import decode_post_processing_profile

        return decode_post_processing_profile(source.model_dump())

    @staticmethod
    def _build_openings(source: Any | None) -> Any | None:
        if source is None:
            return None
        from fpg_core.domain import RoomType
        from fpg_core.floor_plan_openings import (
            DimensionConfig,
            FeaturePolicy,
            FloorPlanOpeningsConfig,
            GeometryConfig,
            InteriorDoorConfig,
            InteriorDoorPolicy,
            ObjectiveConfig,
            SolverConfig,
            WindowPolicy,
        )

        policy = source.policy
        return FloorPlanOpeningsConfig(
            name=source.name,
            enabled_features=tuple(source.enabled_features),
            enabled_constraints=tuple(source.enabled_constraints),
            geometry=GeometryConfig(**source.geometry.model_dump()),
            dimensions=DimensionConfig(**source.dimensions.model_dump()),
            interior_doors=InteriorDoorConfig(
                default=InteriorDoorPolicy(**source.interior_doors.default.model_dump()),
                overrides=tuple(
                    (RoomType(item.room_type), InteriorDoorPolicy(**item.policy.model_dump()))
                    for item in source.interior_doors.overrides
                ),
            ),
            policy=FeaturePolicy(
                allowed_room_pairs=tuple(
                    (RoomType(x.first), RoomType(x.second)) for x in policy.allowed_room_pairs
                ),
                room_door_caps=tuple(
                    (RoomType(x.room_type), x.maximum) for x in policy.room_door_caps
                ),
                secondary_room_priority=tuple(RoomType(v) for v in policy.secondary_room_priority),
                window_room_types=tuple(RoomType(v) for v in policy.window_room_types),
                window_policies=tuple(
                    (RoomType(v.room_type), WindowPolicy(**v.policy.model_dump()))
                    for v in policy.window_policies
                ),
                normal_connection_caps=tuple(
                    (RoomType(v.room_type), v.maximum) for v in policy.normal_connection_caps
                ),
                prevent_duplicate_connections=policy.prevent_duplicate_connections,
                main_side_priority=tuple(policy.main_side_priority),
                secondary_side_priority=tuple(policy.secondary_side_priority),
                window_side_priority=tuple(policy.window_side_priority),
                required_access_room_types=tuple(
                    RoomType(v) for v in policy.required_access_room_types
                ),
                door_placement_priority=tuple(
                    (RoomType(v.room_type), v.priority) for v in policy.door_placement_priority
                ),
            ),
            objective=ObjectiveConfig(tier_order=tuple(source.objective.tier_order)),
            solver=SolverConfig(**source.solver.model_dump()),
        )

    @staticmethod
    def build_floor_scoring(source: Any | None) -> Any | None:
        if source is None:
            return None
        from fpg_core.floor_plan_scoring import decode_scoring_config

        return decode_scoring_config(source.model_dump())

    @staticmethod
    def _validate_resolved_config(config: ResolvedSystemConfiguration) -> None:
        from fpg_core import FpgCoreConfig, validate_fpg_core_config

        assert config.preprocessing is not None
        assert config.candidate_search is not None
        assert config.candidate_scoring is not None
        assert config.floor_plan_solver is not None
        assert config.post_processing is not None
        assert config.openings is not None
        assert config.floor_plan_scoring is not None
        validate_fpg_core_config(
            FpgCoreConfig(
                schema_version=2,
                project_units_per_meter=config.document.project_units_per_meter,
                buildable_space=config.buildable_space,
                preprocessing=config.preprocessing,
                candidate_search=config.candidate_search,
                candidate_scoring=config.candidate_scoring,
                floor_plan_solver=config.floor_plan_solver,
                post_processing=config.post_processing,
                openings=config.openings,
                floor_plan_scoring=config.floor_plan_scoring,
            )
        )

    @staticmethod
    def _format_validation_error(exc: ValidationError) -> str:
        return "; ".join(
            f"{'.'.join(str(p) for p in item.get('loc', ()))}: {item.get('msg', 'invalid value')}"
            for item in exc.errors(include_url=False)
        )
