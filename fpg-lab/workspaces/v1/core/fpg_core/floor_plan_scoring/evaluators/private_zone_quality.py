"""Assess privacy of bedroom-to-bedroom and bedroom-to-bathroom trips."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import fsum
from statistics import mean
from typing import Any

from ...domain import ExecutionMode, RoomType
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
from .common import require_positive, typed_settings

PRIVATE_ZONE_QUALITY_KEY = EvaluatorKey("private_zone_quality")


@dataclass(frozen=True, slots=True)
class PrivateZoneQualitySettings:
    walking_clearance: float = 3.0
    dining_penalty: float = 15.0
    living_penalty: float = 30.0
    other_room_penalty: float = 35.0

    def __post_init__(self) -> None:
        require_positive(self.walking_clearance, "Privacy walking clearance")
        if not (0 <= self.dining_penalty <= self.living_penalty
                <= self.other_room_penalty < 100):
            raise ScoringConfigurationError(
                "Privacy penalties must be ordered: 0 <= dining <= living <= other < 100."
            )

    def penalty(self, room_type: RoomType) -> float:
        if room_type is RoomType.HALLWAY:
            return 0.0
        if room_type is RoomType.DINING_ROOM:
            return self.dining_penalty
        if room_type is RoomType.LIVING_ROOM:
            return self.living_penalty
        if room_type is RoomType.VERANDA:
            return 100.0
        return self.other_room_penalty


def _private_trips(
    context: ScoringContext, cfg: PrivateZoneQualitySettings
) -> tuple[list[dict[str, Any]], int]:
    """Selected private paths, shared by scoring and hallway utilization."""
    return context._measure(("private_trips", cfg), lambda: _compute_private_trips(context, cfg))


def _compute_private_trips(
    context: ScoringContext, cfg: PrivateZoneQualitySettings
) -> tuple[list[dict[str, Any]], int]:
    rooms = {str(room.id): room for room in context.floor_plan.rooms}
    bedrooms = sorted(room_id for room_id, r in rooms.items() if r.room_type is RoomType.BEDROOM)
    bathrooms = sorted(room_id for room_id, r in rooms.items() if r.room_type is RoomType.BATHROOM)
    ensuite_ids = {
        str(r.parent_room_id) for r in rooms.values()
        if r.room_type is RoomType.ATTACHED_BATHROOM and r.parent_room_id is not None
    }
    # The route graph is undirected; evaluate each unique bedroom pair once.
    pairs = list(combinations(bedrooms, 2))
    bath_sources = [r for r in bedrooms if r not in ensuite_ids] if bathrooms else []
    if not pairs and not bath_sources:
        return [], len(ensuite_ids & set(bedrooms))
    if context.room_union is None or not context.room_union.is_valid:
        return [], len(ensuite_ids & set(bedrooms))

    navigation = context._walking_navigation(cfg.walking_clearance)
    penalties = {room_id: cfg.penalty(room.room_type) for room_id, room in rooms.items()}

    def assess(source_id: str, destination_id: str, rule_id: str) -> dict[str, Any]:
        route = navigation.route_with_penalties(source_id, destination_id, penalties)
        intermediate = [
            room_id for room_id in navigation.traversed_room_ids(route)
            if room_id not in (source_id, destination_id)
        ]
        breakdown = [
            {"room_id": room_id, "room_name": rooms[room_id].name,
             "room_type": rooms[room_id].room_type, "penalty": penalties[room_id]}
            for room_id in intermediate
        ]
        total = fsum(penalties[r] for r in intermediate)
        score = max(0.0, 100.0 - total) if route.distance is not None else 0.0
        return {
            "rule_id": rule_id, "source_id": source_id, "destination_id": destination_id,
            "distance": route.distance, "direct_distance": route.direct_distance,
            "points": route.points, "reason": route.reason, "score": score,
            "penalty": min(100.0, total) if route.distance is not None else 100.0,
            "intermediate_rooms": breakdown,
        }

    routes = [assess(a, b, "bedroom_bedroom") for a, b in pairs]
    for source_id in bath_sources:
        candidates = [assess(source_id, target, "bedroom_bathroom") for target in bathrooms]
        # Reachability first, then privacy, then shortest length. Do not
        # substitute someone else's attached bathroom for a public one.
        routes.append(min(candidates, key=lambda r: (
            r["distance"] is None, -r["score"],
            r["distance"] if r["distance"] is not None else float("inf"),
            r["destination_id"],
        )))

    return routes, len(ensuite_ids & set(bedrooms))


class PrivateZoneQualityEvaluator(FloorPlanEvaluator):
    key = PRIVATE_ZONE_QUALITY_KEY
    settings_type = PrivateZoneQualitySettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        cfg = typed_settings(settings, self.settings_type, str(self.key))
        routes, ensuite_count = _private_trips(context, cfg)
        if not routes:
            return EvaluatorResult(self.key, EvaluationStatus.NOT_APPLICABLE, None)
        rooms = {str(room.id): room for room in context.floor_plan.rooms}
        findings = []
        for route in routes:
            ids = (route["source_id"], route["destination_id"])
            if route["distance"] is None:
                findings.append(ScoreFinding(
                    "PRIVATE_ZONE_UNREACHABLE",
                    f"{rooms[ids[0]].name} → {rooms[ids[1]].name}: no walkable private trip.",
                    FindingSeverity.WARNING, ids,
                ))
            elif route["score"] < 100:
                findings.append(ScoreFinding(
                    "PRIVATE_ZONE_EXPOSURE",
                    f"{rooms[ids[0]].name} → {rooms[ids[1]].name}: "
                    f"{route['penalty']:.0f} privacy penalty points.",
                    FindingSeverity.WARNING, ids,
                ))
        return EvaluatorResult(
            self.key, EvaluationStatus.COMPLETED, mean(r["score"] for r in routes),
            findings=tuple(findings),
            metrics=(
                ScoreMetric("bedroom_pair_count", sum(r["rule_id"] == "bedroom_bedroom" for r in routes)),
                ScoreMetric("bathroom_trip_count", sum(r["rule_id"] == "bedroom_bathroom" for r in routes)),
                ScoreMetric("ensuite_bedroom_count", ensuite_count),
                ScoreMetric("fully_private_trip_count", sum(r["score"] == 100 for r in routes)),
                ScoreMetric("unreachable_private_trip_count", sum(r["distance"] is None for r in routes)),
                ScoreMetric("veranda_trip_count", sum(
                    any(room["room_type"] is RoomType.VERANDA for room in r["intermediate_rooms"])
                    for r in routes
                )),
            ),
            visualization_payload={"routes": routes, "clearance": cfg.walking_clearance}
            if context.mode is ExecutionMode.DEBUG else None,
        )
