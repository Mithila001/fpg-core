"""Architectural ventilation scoring kept separate from airflow computation."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from math import isclose, isfinite
from typing import cast

from ...domain import RoomId, RoomType
from ...floor_plan_ventilation import (
    AggregatedRoomPhysicalMetrics,
    AnalysisStatus,
    DirectionAnalysisStatus,
    MetricAvailability,
    NaturalVentilationAnalysis,
    PhysicalMetricsConfig,
    PressureSolverConfig,
    RoomPhysicalMetrics,
    VentilationConfig,
    WindDirection,
    analyze_natural_ventilation,
)
from ...geometry_analysis import WallAnalysisConfig
from ..context import ScoringContext
from ..exceptions import ScoringConfigurationError, ScoringInputError
from ..types import (
    EvaluationStatus,
    EvaluatorKey,
    EvaluatorResult,
    FindingSeverity,
    ScoreFinding,
    ScoreMetric,
)
from .base import FloorPlanEvaluator
from .common import clamp_score, typed_settings

NATURAL_VENTILATION_KEY = EvaluatorKey("natural_ventilation")


@dataclass(frozen=True, slots=True)
class VentilationRoomRule:
    room_type: RoomType
    eligible: bool
    target_age_based_ach: float | None = None
    importance_weight: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.room_type, RoomType):
            raise ScoringConfigurationError("Ventilation room rules require a RoomType.")
        if type(self.eligible) is not bool:
            raise ScoringConfigurationError("Ventilation eligibility must be boolean.")
        if self.eligible:
            for name, value in (
                ("target age-based ACH", self.target_age_based_ach),
                ("importance weight", self.importance_weight),
            ):
                if (value is None or isinstance(value, bool)
                        or not isinstance(value, (int, float))
                        or not isfinite(value) or value <= 0):
                    raise ScoringConfigurationError(
                        f"Eligible-room {name} must be finite and greater than zero."
                    )
        elif self.target_age_based_ach is not None or self.importance_weight is not None:
            raise ScoringConfigurationError(
                "Ineligible room rules must not assign a target or importance weight."
            )


DEFAULT_VENTILATION_ROOM_RULES = (
    VentilationRoomRule(RoomType.BEDROOM, True, 4.0, 1.5),
    VentilationRoomRule(RoomType.LIVING_ROOM, True, 4.0, 1.5),
    VentilationRoomRule(RoomType.DINING_ROOM, True, 3.0, 1.0),
    VentilationRoomRule(RoomType.KITCHEN, True, 6.0, 1.2),
    VentilationRoomRule(RoomType.BATHROOM, True, 6.0, 1.0),
    VentilationRoomRule(RoomType.ATTACHED_BATHROOM, True, 6.0, 1.0),
    VentilationRoomRule(RoomType.HALLWAY, False),
    VentilationRoomRule(RoomType.VERANDA, False),
    VentilationRoomRule(RoomType.GARAGE, False),
)


def _weight_group(values: tuple[float, ...], label: str) -> None:
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float))
        or not isfinite(value) or value < 0
        for value in values
    ):
        raise ScoringConfigurationError(f"{label} weights must be finite and non-negative.")
    if not isclose(sum(values), 1.0, rel_tol=0.0, abs_tol=1e-9):
        raise ScoringConfigurationError(f"{label} weights must sum to one.")


@dataclass(frozen=True, slots=True)
class NaturalVentilationScoringConfig:
    room_rules: tuple[VentilationRoomRule, ...] = DEFAULT_VENTILATION_ROOM_RULES
    reliability_threshold: float = 0.80
    mean_directional_score_weight: float = 0.60
    worst_direction_score_weight: float = 0.25
    reliability_score_weight: float = 0.15
    weighted_room_mean_weight: float = 0.75
    weakest_room_weight: float = 0.25
    insufficient_renewal_score_threshold: float = 80.0
    source_attribution_fraction_threshold: float = 0.25

    def __post_init__(self) -> None:
        rules = tuple(self.room_rules)
        if any(not isinstance(rule, VentilationRoomRule) for rule in rules):
            raise ScoringConfigurationError("room_rules must contain VentilationRoomRule values.")
        if {rule.room_type for rule in rules} != set(RoomType) or len(rules) != len(RoomType):
            raise ScoringConfigurationError("room_rules must define every canonical RoomType once.")
        object.__setattr__(self, "room_rules", rules)
        if (isinstance(self.reliability_threshold, bool)
                or not isinstance(self.reliability_threshold, (int, float))
                or not isfinite(self.reliability_threshold)
                or not 0 <= self.reliability_threshold <= 1):
            raise ScoringConfigurationError("reliability_threshold must be within [0, 1].")
        _weight_group((
            self.mean_directional_score_weight,
            self.worst_direction_score_weight,
            self.reliability_score_weight,
        ), "room score")
        _weight_group((self.weighted_room_mean_weight, self.weakest_room_weight), "floor-plan score")
        if (
            isinstance(self.insufficient_renewal_score_threshold, bool)
            or not isinstance(self.insufficient_renewal_score_threshold, (int, float))
            or not isfinite(self.insufficient_renewal_score_threshold)
            or not 0 <= self.insufficient_renewal_score_threshold <= 100
        ):
            raise ScoringConfigurationError(
                "insufficient_renewal_score_threshold must be within [0, 100]."
            )
        if (
            isinstance(self.source_attribution_fraction_threshold, bool)
            or not isinstance(self.source_attribution_fraction_threshold, (int, float))
            or not isfinite(self.source_attribution_fraction_threshold)
            or not 0 <= self.source_attribution_fraction_threshold <= 1
        ):
            raise ScoringConfigurationError(
                "source_attribution_fraction_threshold must be within [0, 1]."
            )

    def rule_for(self, room_type: RoomType) -> VentilationRoomRule:
        return next(rule for rule in self.room_rules if rule.room_type is room_type)


@dataclass(frozen=True, slots=True)
class NaturalVentilationEvaluatorSettings:
    scoring_config: NaturalVentilationScoringConfig = field(
        default_factory=NaturalVentilationScoringConfig
    )
    ventilation_config: VentilationConfig = field(default_factory=VentilationConfig)
    solver_config: PressureSolverConfig = field(default_factory=PressureSolverConfig)
    metrics_config: PhysicalMetricsConfig = field(default_factory=PhysicalMetricsConfig)
    wall_analysis_config: WallAnalysisConfig = field(default_factory=WallAnalysisConfig)

    def __post_init__(self) -> None:
        if not isinstance(self.scoring_config, NaturalVentilationScoringConfig):
            raise ScoringConfigurationError("scoring_config must be a NaturalVentilationScoringConfig.")
        if not isinstance(self.ventilation_config, VentilationConfig):
            raise ScoringConfigurationError("ventilation_config must be a VentilationConfig.")
        if not isinstance(self.solver_config, PressureSolverConfig):
            raise ScoringConfigurationError("solver_config must be a PressureSolverConfig.")
        if not isinstance(self.metrics_config, PhysicalMetricsConfig):
            raise ScoringConfigurationError("metrics_config must be a PhysicalMetricsConfig.")
        if not isinstance(self.wall_analysis_config, WallAnalysisConfig):
            raise ScoringConfigurationError("wall_analysis_config must be a WallAnalysisConfig.")


DEFAULT_NATURAL_VENTILATION_SETTINGS = NaturalVentilationEvaluatorSettings()


class VentilationEvaluationStatus(StrEnum):
    COMPLETED = "completed"
    INCOMPLETE = "incomplete"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True, slots=True)
class DirectionalRoomVentilationScore:
    wind_direction: WindDirection
    weight: float
    direction_status: DirectionAnalysisStatus
    age_based_ach: float | None
    target_age_based_ach: float | None
    score: float | None
    meets_reliability_threshold: bool | None
    physical_metric_status: MetricAvailability
    physical_metrics: RoomPhysicalMetrics | None


@dataclass(frozen=True, slots=True)
class RoomVentilationEvaluation:
    room_id: RoomId
    room_type: RoomType
    eligible: bool
    target_age_based_ach: float | None
    importance_weight: float | None
    directional_scores: tuple[DirectionalRoomVentilationScore, ...]
    weighted_mean_directional_score: float | None
    worst_direction_score: float | None
    worst_direction: WindDirection | None
    reliability_score: float | None
    reliable_directions: tuple[WindDirection, ...]
    unreliable_directions: tuple[WindDirection, ...]
    unavailable_directions: tuple[WindDirection, ...]
    score: float | None
    complete: bool
    findings: tuple[ScoreFinding, ...]


@dataclass(frozen=True, slots=True)
class NaturalVentilationEvaluation:
    status: VentilationEvaluationStatus
    overall_score: float | None
    importance_weighted_room_mean: float | None
    weakest_room_score: float | None
    weakest_room_id: RoomId | None
    eligible_room_count: int
    rooms: tuple[RoomVentilationEvaluation, ...]
    analysis: NaturalVentilationAnalysis | None
    scoring_config: NaturalVentilationScoringConfig
    findings: tuple[ScoreFinding, ...]


def _physical_metric_for_direction(
    room: AggregatedRoomPhysicalMetrics,
    direction: WindDirection,
) -> RoomPhysicalMetrics | None:
    return next(
        (item.metrics for item in room.directional_metrics if item.wind_direction is direction),
        None,
    )


def _room_findings(
    room_id: RoomId,
    room_type: RoomType,
    directions: tuple[DirectionalRoomVentilationScore, ...],
    mean_score: float | None,
    worst_score: float | None,
    reliability: float | None,
    reliable: tuple[WindDirection, ...],
    config: NaturalVentilationScoringConfig,
    physical_room: AggregatedRoomPhysicalMetrics | None,
) -> tuple[ScoreFinding, ...]:
    findings: list[ScoreFinding] = []
    if mean_score is not None and mean_score < config.insufficient_renewal_score_threshold:
        findings.append(ScoreFinding(
            "VENTILATION_INSUFFICIENT_EFFECTIVE_RENEWAL",
            f"{room_type.value} '{room_id}' has low weighted age-based ACH relative to its target.",
            FindingSeverity.WARNING,
            (str(room_id),),
            (ScoreMetric("weighted_directional_score", mean_score, "score_0_100"),),
        ))
    valid_scores = tuple(item for item in directions if item.score is not None)
    cutoff = 100.0 * config.reliability_threshold
    if valid_scores and reliable and any(cast(float, item.score) < cutoff for item in valid_scores):
        findings.append(ScoreFinding(
            "VENTILATION_DIRECTION_DEPENDENT",
            f"{room_type.value} '{room_id}' meets its renewal threshold in some wind directions but not others.",
            FindingSeverity.WARNING,
            (str(room_id), *(direction.value for direction in reliable)),
            (ScoreMetric("worst_direction_score", worst_score or 0.0, "score_0_100"),),
        ))
    if len(directions) == len(WindDirection) and all(
        item.physical_metric_status is MetricAvailability.STAGNANT for item in directions
    ):
        findings.append(ScoreFinding(
            "VENTILATION_CONSISTENTLY_STAGNANT",
            f"{room_type.value} '{room_id}' has no sustained outdoor-air renewal in any standard wind direction.",
            FindingSeverity.WARNING,
            (str(room_id),),
        ))
    if physical_room is not None:
        for source in physical_room.source_attribution:
            fraction = source.maximum_fraction
            if fraction is None or fraction < config.source_attribution_fraction_threshold:
                continue
            findings.append(ScoreFinding(
                "VENTILATION_UPSTREAM_SOURCE_ATTRIBUTION",
                f"Air entering '{room_id}' includes airflow traced through {source.source_type.value}; this is a flow-path diagnostic, not pollutant concentration.",
                FindingSeverity.INFO,
                (str(room_id), source.source_type.value,
                 source.maximum_direction.value if source.maximum_direction else ""),
                (
                    ScoreMetric("maximum_incoming_source_fraction", fraction, "fraction"),
                    ScoreMetric("represented_directional_weight", source.coverage_weight, "weight"),
                ),
            ))
    return tuple(findings)


def _physical_findings(analysis: NaturalVentilationAnalysis) -> tuple[ScoreFinding, ...]:
    grouped: dict[tuple[str, RoomId | None], list] = {}
    for diagnostic in analysis.diagnostics:
        if diagnostic.code in {"room_stagnant_direction", "room_consistently_stagnant"}:
            continue
        grouped.setdefault((diagnostic.code, diagnostic.room_id), []).append(diagnostic)
    findings = []
    for (code, room_id), diagnostics in grouped.items():
        directions = tuple(sorted({
            item.wind_direction.value for item in diagnostics if item.wind_direction is not None
        }))
        severe = any(
            term in code for term in ("failed", "unavailable", "failure", "incomplete")
        )
        findings.append(ScoreFinding(
            f"VENTILATION_PHYSICAL_{code.upper()}",
            diagnostics[0].message,
            FindingSeverity.ERROR if severe else FindingSeverity.INFO,
            tuple(dict.fromkeys((str(room_id), *directions))) if room_id is not None else directions,
        ))
    return tuple(findings)


def score_natural_ventilation_analysis(
    analysis: NaturalVentilationAnalysis,
    config: NaturalVentilationScoringConfig,
) -> NaturalVentilationEvaluation:
    """Apply architectural scoring rules to an existing physical analysis."""
    if not isinstance(analysis, NaturalVentilationAnalysis):
        raise ScoringInputError("analysis must be a NaturalVentilationAnalysis.")
    if not isinstance(config, NaturalVentilationScoringConfig):
        raise ScoringConfigurationError("config must be a NaturalVentilationScoringConfig.")
    direction_ids = tuple(item.wind_direction for item in analysis.directions)
    valid_directions = (
        len(direction_ids) == len(WindDirection)
        and set(direction_ids) == set(WindDirection)
        and all(isfinite(item.weight) and item.weight >= 0 for item in analysis.directions)
        and isclose(sum(item.weight for item in analysis.directions), 1.0, rel_tol=0.0, abs_tol=1e-9)
    )
    if not valid_directions:
        return NaturalVentilationEvaluation(
            VentilationEvaluationStatus.INCOMPLETE, None, None, None, None, 0, (), analysis, config,
            (ScoreFinding(
                "VENTILATION_DIRECTION_SET_INVALID",
                "Physical analysis does not contain one valid weighted result for each standard wind direction.",
                FindingSeverity.ERROR,
            ),),
        )

    room_results = []
    required_metrics_available = (
        analysis.status is AnalysisStatus.COMPLETE
        and all(item.status is DirectionAnalysisStatus.COMPLETE for item in analysis.directions)
    )
    for physical_room in analysis.rooms:
        rule = config.rule_for(physical_room.room_type)
        directional = []
        for direction in analysis.directions:
            metrics = _physical_metric_for_direction(physical_room, direction.wind_direction)
            status = metrics.air_age_status if metrics is not None else MetricAvailability.FAILED
            age = metrics.age_based_ach if metrics is not None else None
            available = (
                age is not None and isfinite(age) and age >= 0
                and status is not MetricAvailability.FAILED
            )
            score = (
                clamp_score(100.0 * min(1.0, cast(float, age) / rule.target_age_based_ach))
                if rule.eligible and available and rule.target_age_based_ach is not None
                else None
            )
            reliable = (
                score >= 100.0 * config.reliability_threshold
                if score is not None and direction.status is DirectionAnalysisStatus.COMPLETE
                else None
            )
            directional.append(DirectionalRoomVentilationScore(
                direction.wind_direction,
                direction.weight,
                direction.status,
                age if available else None,
                rule.target_age_based_ach if rule.eligible else None,
                score,
                reliable,
                status,
                metrics,
            ))
        direction_tuple = tuple(directional)
        if rule.eligible:
            valid_scores = tuple(
                item for item in direction_tuple
                if item.score is not None and item.direction_status is DirectionAnalysisStatus.COMPLETE
            )
            unavailable = tuple(
                item.wind_direction for item in direction_tuple
                if item.score is None or item.direction_status is not DirectionAnalysisStatus.COMPLETE
            )
            positive_weight_unavailable = any(
                (item.score is None or item.direction_status is not DirectionAnalysisStatus.COMPLETE)
                and item.weight > 0 for item in direction_tuple
            )
            weighted_mean = (
                sum(
                    item.weight * item.score for item in direction_tuple
                    if item.score is not None and item.direction_status is DirectionAnalysisStatus.COMPLETE
                )
                if not positive_weight_unavailable else None
            )
            worst = min(valid_scores, key=lambda item: cast(float, item.score)) if len(valid_scores) == len(WindDirection) else None
            reliable_directions = tuple(
                item.wind_direction for item in direction_tuple if item.meets_reliability_threshold is True
            )
            unreliable_directions = tuple(
                item.wind_direction for item in direction_tuple
                if item.meets_reliability_threshold is False
            )
            reliable_weight = sum(
                item.weight for item in direction_tuple if item.meets_reliability_threshold is True
            )
            reliability = (
                100.0 * reliable_weight
                if not positive_weight_unavailable else None
            )
            complete = len(valid_scores) == len(WindDirection)
            score = None
            if complete and weighted_mean is not None and worst is not None and reliability is not None:
                score = clamp_score(
                    config.mean_directional_score_weight * weighted_mean
                    + config.worst_direction_score_weight * cast(float, worst.score)
                    + config.reliability_score_weight * reliability
                )
            required_metrics_available = required_metrics_available and complete
            mean_score, worst_score, worst_direction = (
                weighted_mean,
                worst.score if worst is not None else None,
                worst.wind_direction if worst is not None else None,
            )
        else:
            unavailable = tuple(
                item.wind_direction for item in direction_tuple if item.physical_metrics is None
            )
            reliable_directions = ()
            unreliable_directions = ()
            weighted_mean = None
            worst_score = None
            worst_direction = None
            reliability = None
            complete = True
            score = None
            mean_score = None
        room_findings = _room_findings(
            physical_room.room_id,
            physical_room.room_type,
            direction_tuple,
            mean_score,
            worst_score,
            reliability,
            reliable_directions,
            config,
            physical_room,
        ) if rule.eligible else ()
        room_results.append(RoomVentilationEvaluation(
            physical_room.room_id,
            physical_room.room_type,
            rule.eligible,
            rule.target_age_based_ach,
            rule.importance_weight,
            direction_tuple,
            weighted_mean,
            worst_score,
            worst_direction,
            reliability,
            reliable_directions,
            unreliable_directions,
            unavailable,
            score,
            complete,
            room_findings,
        ))

    eligible_rooms = tuple(item for item in room_results if item.eligible)
    findings = [finding for room in room_results for finding in room.findings]
    findings.extend(_physical_findings(analysis))
    if not eligible_rooms:
        findings.append(ScoreFinding(
            "VENTILATION_NO_ELIGIBLE_ROOMS",
            "No floor-plan rooms are eligible for direct ventilation scoring.",
            FindingSeverity.INFO,
        ))
        evaluation_status = VentilationEvaluationStatus.NOT_APPLICABLE
        room_mean = weakest_score = overall_score = None
        weakest_id = None
    else:
        scored_rooms = tuple(item for item in eligible_rooms if item.score is not None)
        weakest = min(scored_rooms, key=lambda item: (item.score, str(item.room_id))) if scored_rooms else None
        weakest_score = weakest.score if weakest is not None else None
        weakest_id = weakest.room_id if weakest is not None else None
        room_mean = None
        overall_score = None
        if len(scored_rooms) == len(eligible_rooms):
            importance_sum = sum(cast(float, item.importance_weight) for item in eligible_rooms)
            room_mean = sum(
                cast(float, item.score) * cast(float, item.importance_weight)
                for item in eligible_rooms
            ) / importance_sum
            if required_metrics_available and weakest_score is not None:
                overall_score = clamp_score(
                    config.weighted_room_mean_weight * room_mean
                    + config.weakest_room_weight * weakest_score
                )
        evaluation_status = (
            VentilationEvaluationStatus.COMPLETED
            if overall_score is not None and required_metrics_available
            else VentilationEvaluationStatus.INCOMPLETE
        )
        if evaluation_status is VentilationEvaluationStatus.INCOMPLETE:
            findings.append(ScoreFinding(
                "VENTILATION_EVALUATION_INCOMPLETE",
                "One or more required wind-direction or room age-based ACH results are unavailable; no overall ventilation score is reported.",
                FindingSeverity.ERROR,
                tuple(item.wind_direction.value for item in analysis.directions
                      if item.status.value != "complete"),
            ))
    return NaturalVentilationEvaluation(
        evaluation_status, overall_score, room_mean, weakest_score, weakest_id, len(eligible_rooms),
        tuple(room_results), analysis, config, tuple(findings),
    )


class NaturalVentilationEvaluator(FloorPlanEvaluator):
    @property
    def key(self) -> EvaluatorKey:
        return NATURAL_VENTILATION_KEY

    @property
    def settings_type(self) -> type[object]:
        return NaturalVentilationEvaluatorSettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        config = typed_settings(settings, NaturalVentilationEvaluatorSettings, str(self.key))
        if not any(config.scoring_config.rule_for(room.room_type).eligible for room in context.rooms):
            details = NaturalVentilationEvaluation(
                VentilationEvaluationStatus.NOT_APPLICABLE, None, None, None, None, 0, (), None,
                config.scoring_config,
                (ScoreFinding(
                    "VENTILATION_NO_ELIGIBLE_ROOMS",
                    "No floor-plan rooms are eligible for direct ventilation scoring.",
                    FindingSeverity.INFO,
                ),),
            )
            return EvaluatorResult(
                self.key,
                EvaluationStatus.NOT_APPLICABLE,
                None,
                details.findings,
                visualization_payload=details,
            )
        try:
            analysis = analyze_natural_ventilation(
                context.floor_plan, config.ventilation_config, config.solver_config,
                config.metrics_config, config.wall_analysis_config,
            ).result
            details = score_natural_ventilation_analysis(analysis, config.scoring_config)
        except (AssertionError, MemoryError):
            raise
        except Exception as exc:
            return self._failed_result(config, str(exc))
        if details.status is VentilationEvaluationStatus.INCOMPLETE:
            reason = "; ".join(finding.message for finding in details.findings) or "Ventilation analysis was incomplete."
            return self._failed_result(config, reason, analysis)
        if details.status is VentilationEvaluationStatus.NOT_APPLICABLE:
            return EvaluatorResult(
                self.key, EvaluationStatus.NOT_APPLICABLE, None, details.findings,
                visualization_payload=details,
            )
        return EvaluatorResult(
            self.key,
            EvaluationStatus.COMPLETED,
            details.overall_score,
            details.findings,
            metrics=(
                (ScoreMetric("overall_ventilation_score", details.overall_score, "score_0_100"),)
                if details.overall_score is not None else ()
            ),
            visualization_payload=details,
        )

    def _failed_result(self, config, reason, analysis=None) -> EvaluatorResult:
        message = f"Natural ventilation computation failed: {reason}"
        details = NaturalVentilationEvaluation(
            VentilationEvaluationStatus.INCOMPLETE, 0.0, None, None, None, 0, (),
            analysis, config.scoring_config,
            (ScoreFinding("VENTILATION_COMPUTATION_FAILED", message, FindingSeverity.ERROR),),
        )
        return EvaluatorResult(
            self.key, EvaluationStatus.COMPLETED, 0.0, details.findings,
            metrics=(ScoreMetric("overall_ventilation_score", 0.0, "score_0_100"),),
            visualization_payload=details,
        )


__all__ = [
    "DEFAULT_NATURAL_VENTILATION_SETTINGS",
    "DEFAULT_VENTILATION_ROOM_RULES",
    "NATURAL_VENTILATION_KEY",
    "DirectionalRoomVentilationScore",
    "NaturalVentilationEvaluation",
    "NaturalVentilationEvaluator",
    "NaturalVentilationEvaluatorSettings",
    "NaturalVentilationScoringConfig",
    "RoomVentilationEvaluation",
    "VentilationEvaluationStatus",
    "VentilationRoomRule",
    "score_natural_ventilation_analysis",
]
