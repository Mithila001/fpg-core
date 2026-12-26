"""Score walking distances and detours between functional rooms."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean

from ...domain import RoomType
from ..context import ScoringContext
from ..exceptions import ScoringConfigurationError
from ..types import (
    EvaluationStatus,
    EvaluatorKey,
    EvaluatorResult,
    FindingSeverity,
    ScoreFinding,
    ScoreMetric,
)
from .base import FloorPlanEvaluator
from .common import clamp_score, require_non_negative, require_positive, typed_settings
from .room_relationship_quality import _DistanceRule

FLOOR_TRAFFIC_QUALITY_KEY = EvaluatorKey("floor_traffic_quality")


@dataclass(frozen=True, slots=True, kw_only=True)
class FloorTrafficRule(_DistanceRule):
    source_type: RoomType
    target_type: RoomType

    def __post_init__(self) -> None:
        _DistanceRule.__post_init__(self)
        if not isinstance(self.source_type, RoomType) or not isinstance(
            self.target_type, RoomType
        ):
            raise ScoringConfigurationError(
                "Traffic rules require canonical RoomType values."
            )


@dataclass(frozen=True, slots=True)
class FloorTrafficQualitySettings:
    route_rules: tuple[FloorTrafficRule, ...] = ()
    walking_clearance: float = 3.0
    ideal_detour_ratio: float = 1.3
    zero_score_detour_ratio: float = 2.5
    distance_weight: float = 0.8
    detour_weight: float = 0.2

    def __post_init__(self) -> None:
        if not all(isinstance(rule, FloorTrafficRule) for rule in self.route_rules):
            raise ScoringConfigurationError("Expected FloorTrafficRule rules.")
        ids = [rule.rule_id.strip() for rule in self.route_rules]
        if len(ids) != len(set(ids)):
            raise ScoringConfigurationError("Traffic rule IDs must be unique.")
        require_positive(self.walking_clearance, "Walking clearance")
        require_positive(self.ideal_detour_ratio, "Ideal detour ratio")
        require_positive(self.zero_score_detour_ratio, "Zero-score detour ratio")
        require_non_negative(self.distance_weight, "Distance weight")
        require_non_negative(self.detour_weight, "Detour weight")
        if (
            self.ideal_detour_ratio < 1
            or self.zero_score_detour_ratio <= self.ideal_detour_ratio
        ):
            raise ScoringConfigurationError(
                "Detour ratios must satisfy 1 <= ideal < zero-score."
            )
        if not self.distance_weight and not self.detour_weight:
            raise ScoringConfigurationError(
                "At least one traffic contribution must have weight."
            )


class FloorTrafficQualityEvaluator(FloorPlanEvaluator):
    @property
    def key(self) -> EvaluatorKey:
        return FLOOR_TRAFFIC_QUALITY_KEY

    @property
    def settings_type(self) -> type[object]:
        return FloorTrafficQualitySettings

    def evaluate(
        self, context: ScoringContext, settings: object, *, complete_bedroom_routes: bool = False
    ) -> EvaluatorResult:
        config = typed_settings(settings, FloorTrafficQualitySettings, str(self.key))
        navigation = context._walking_navigation(config.walking_clearance)
        details_enabled = context.include_details
        weighted_scores = []
        weighted_distances = []
        weighted_detours = []
        details = []
        findings = []
        ensuite_ids = {
            room.parent_room_id for room in context.floor_plan.rooms
            if room.room_type is RoomType.ATTACHED_BATHROOM and room.parent_room_id is not None
        }
        for rule in config.route_rules:
            if not rule.enabled:
                continue
            sources = [
                r for r in context.floor_plan.rooms if r.room_type is rule.source_type
            ]
            targets = [
                r
                for r in context.floor_plan.rooms
                if r.room_type is rule.target_type
                or (
                    rule.target_type is RoomType.BATHROOM
                    and r.room_type is RoomType.ATTACHED_BATHROOM
                )
            ]
            bedroom_bathroom = (
                complete_bedroom_routes and rule.source_type is RoomType.BEDROOM
                and rule.target_type is RoomType.BATHROOM
            )
            bedroom_pairs = (
                complete_bedroom_routes and rule.source_type is RoomType.BEDROOM
                and rule.target_type is RoomType.BEDROOM
            )
            every_destination = bedroom_pairs or (
                complete_bedroom_routes and rule.source_type is RoomType.LIVING_ROOM
                and rule.target_type is RoomType.BEDROOM
            )
            if bedroom_bathroom:
                sources = [room for room in sources if room.id not in ensuite_ids]
                targets = [room for room in targets if room.room_type is RoomType.BATHROOM]
            scores = []
            distance_scores = []
            detour_scores = []
            routes = []
            for source in sources:
                eligible = [
                    r
                    for r in targets
                    if r.id != source.id
                    and (not bedroom_pairs or r.id > source.id)
                    and (
                        r.room_type is not RoomType.ATTACHED_BATHROOM
                        or (
                            source.room_type is RoomType.BEDROOM
                            and r.parent_room_id == source.id
                        )
                    )
                ]
                if not eligible:
                    continue
                candidates = [
                    navigation.route(source.id, target.id) for target in eligible
                ]
                reachable = [
                    route for route in candidates if route.distance is not None
                ]
                selected = candidates if every_destination else [
                    min(reachable, key=lambda r: (r.distance, r.destination_id))
                    if reachable else candidates[0]
                ]
                for route in selected:
                    ratio = None
                    score = distance_score = detour = 0.0
                    if route.distance is not None:
                        direct = route.direct_distance or 0.0
                        ratio = (
                            route.distance / direct
                            if direct > 1e-9
                            else (1.0 if route.distance <= 1e-9 else None)
                        )
                        detour = (
                            0.0
                            if ratio is None
                            else clamp_score(
                                100
                                * (config.zero_score_detour_ratio - ratio)
                                / (
                                    config.zero_score_detour_ratio
                                    - config.ideal_detour_ratio
                                )
                            )
                        )
                        scale = max(config.distance_weight, config.detour_weight)
                        dw, tw = (
                            config.distance_weight / scale,
                            config.detour_weight / scale,
                        )
                        distance_score = rule.score(route.distance)
                        score = (distance_score * dw + detour * tw) / (dw + tw)
                    scores.append(score)
                    distance_scores.append(distance_score)
                    detour_scores.append(detour)
                    if route.distance is None:
                        findings.append(
                            ScoreFinding(
                                "TRAFFIC_ROUTE_UNREACHABLE",
                                route.reason or "Route is unreachable",
                                FindingSeverity.WARNING,
                                (source.id, route.destination_id),
                            )
                        )
                    if details_enabled:
                        routes.append(
                            {
                                "source_id": source.id,
                                "destination_id": route.destination_id,
                                "distance": route.distance,
                                "direct_distance": route.direct_distance,
                                "detour_ratio": ratio,
                                "score": score,
                                "distance_score": distance_score,
                                "detour_score": detour,
                                "points": route.points,
                                "reason": route.reason,
                            }
                        )
            if scores:
                value = mean(scores)
                weighted_scores.append((value, rule.weight))
                weighted_distances.append((mean(distance_scores), rule.weight))
                weighted_detours.append((mean(detour_scores), rule.weight))
                if details_enabled:
                    details.append({"rule": rule, "score": value, "routes": routes})
        if not weighted_scores:
            return EvaluatorResult(self.key, EvaluationStatus.NOT_APPLICABLE, None)
        scale = max(weight for _, weight in weighted_scores)
        score = sum(value * (weight / scale) for value, weight in weighted_scores)
        denominator = sum(weight / scale for _, weight in weighted_scores)
        score /= denominator
        distance_score = sum(value * (weight / scale) for value, weight in weighted_distances) / denominator
        detour_score = sum(value * (weight / scale) for value, weight in weighted_detours) / denominator
        return EvaluatorResult(
            self.key,
            EvaluationStatus.COMPLETED,
            clamp_score(score),
            findings=tuple(findings),
            metrics=(ScoreMetric("applicable_rule_count", len(weighted_scores)),
                     ScoreMetric("distance_score", clamp_score(distance_score)),
                     ScoreMetric("detour_score", clamp_score(detour_score)))
            if details_enabled
            else (),
            visualization_payload={"rules": details} if details_enabled else None,
        )
