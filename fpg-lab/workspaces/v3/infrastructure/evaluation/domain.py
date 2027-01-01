"""Immutable V3 evaluation domain values; no Lab or Core imports."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from types import MappingProxyType
from typing import Any


class RoomType(StrEnum):
    BEDROOM = "bedroom"
    BATHROOM = "bathroom"
    ATTACHED_BATHROOM = "attached_bathroom"
    LIVING_ROOM = "living_room"
    KITCHEN = "kitchen"
    DINING_ROOM = "dining_room"
    VERANDA = "veranda"
    GARAGE = "garage"
    HALLWAY = "hallway"


class OpeningKind(StrEnum):
    DOOR = "door"
    PASSAGE = "passage"
    WINDOW = "window"


class OpeningRole(StrEnum):
    CONNECTION = "connection"
    MAIN_ENTRANCE = "main_entrance"
    SECONDARY_ENTRANCE = "secondary_entrance"
    DAYLIGHT = "daylight"
    VEHICLE_ACCESS = "vehicle_access"


@dataclass(frozen=True, slots=True)
class Point2:
    x: Decimal
    y: Decimal


@dataclass(frozen=True, slots=True)
class Polygon2:
    vertices: tuple[Point2, ...]


@dataclass(frozen=True, slots=True)
class Room:
    id: str
    type: RoomType
    polygon: Polygon2
    attached_to: str | None = None
    name: str | None = None


@dataclass(frozen=True, slots=True)
class Opening:
    id: str
    kind: OpeningKind
    role: OpeningRole
    segment: tuple[Point2, Point2]
    rooms: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RoomRequirement:
    id: str
    type: RoomType
    size: str
    attached_to: str | None = None


@dataclass(frozen=True, slots=True)
class Requirements:
    buildable: Polygon2
    front: str
    size: str
    rooms: tuple[RoomRequirement, ...]
    max_occupied_area: Decimal | None = None
    required_openings: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Candidate:
    rooms: tuple[Room, ...]
    openings: tuple[Opening, ...]


@dataclass(frozen=True, slots=True)
class RouteRequirement:
    """Trusted, typed route relationship used by critical circulation checks."""

    requirement_id: str
    rule_id: str
    source_selection: str
    source_role: str | None
    source_room_types: tuple[str, ...]
    destination_selection: str
    destination_room_types: tuple[str, ...]
    target_cardinality: str
    applicability: str
    required_reachability: bool
    prohibited_intermediate_types: tuple[str, ...]
    permitted_intermediate_types: tuple[str, ...]
    endpoint_exceptions: tuple[str, ...]
    conditional_exemption: str
    missing_target_behavior: str
    max_distance: float | None
    preferred_distance: float | None
    preferred_detour: float | None
    intermediate_room_penalties: tuple[tuple[str, float], ...]
    aggregation: str
    quality_route_key: str | None = None


def canonical_candidate(candidate: Candidate) -> Candidate:
    """Normalize collection ordering used for evaluator provenance identity."""
    return Candidate(
        tuple(sorted(candidate.rooms, key=lambda room: room.id)),
        tuple(sorted(candidate.openings, key=lambda opening: opening.id)),
    )


@dataclass(frozen=True, slots=True)
class Policy:
    data: Any
    fingerprint: str
    profile_id: str
    route_requirements: tuple[RouteRequirement, ...] = ()


@dataclass(frozen=True, slots=True)
class Finding:
    rule_id: str
    code: str
    message: str
    subjects: tuple[str, ...] = ()
    actual: Any = None
    expected: Any = None
    units: str | None = None
    evidence: Any = None


@dataclass(frozen=True, slots=True)
class RuleResult:
    rule_id: str
    status: str
    findings: tuple[Finding, ...] = ()
    measurements: Any = None
    reason: str | None = None
    applicability: str = "applicable"
    raw_score: float | None = None
    stage: str | None = None
    category: str | None = None
    rule_name: str | None = None


@dataclass(frozen=True, slots=True)
class StageResult:
    status: str
    results: tuple[RuleResult, ...] = ()
    reason: str | None = None
    score: float | None = None
    coverage: Any = None


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    validity: str
    rules: tuple[RuleResult, ...]
    findings: tuple[Finding, ...]
    measurements: Any
    policy_fingerprint: str
    provenance: Provenance
    quality_status: str = "not_evaluated"
    quality_score: float | None = None
    quality_rules: tuple[RuleResult, ...] = ()
    domain_scores: Any = None
    domain_weights: Any = None
    coverage: Any = None
    execution_status: str = "completed"
    schema_version: int = 2
    foundational: StageResult | None = None
    critical: StageResult | None = None
    functional: StageResult | None = None
    critical_satisfaction: float | None = None
    critical_score_ceiling: float | None = None
    raw_functional_score: float | None = None
    final_score: float | None = None
    acceptance_status: str = "undetermined"


@dataclass(frozen=True, slots=True)
class ExecutionOptions:
    detail_level: str = "detailed"


@dataclass(frozen=True, slots=True)
class Provenance:
    evaluator_version: str
    candidate_fingerprint: str
    requirements_fingerprint: str
    policy_fingerprint: str


def freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(freeze(item) for item in value)
    return value


def thaw(value: Any) -> Any:
    if isinstance(value, MappingProxyType):
        return {key: thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [thaw(item) for item in value]
    return value


def fingerprint(value: Any) -> str:
    def normalize(item):
        if isinstance(item, Decimal):
            return format(item, "f")
        if isinstance(item, StrEnum):
            return item.value
        if hasattr(item, "__dataclass_fields__"):
            return {key: normalize(getattr(item, key)) for key in item.__dataclass_fields__}
        if isinstance(item, (tuple, list)):
            return [normalize(part) for part in item]
        if isinstance(item, dict):
            return {key: normalize(part) for key, part in sorted(item.items())}
        return item

    contents = json.dumps(normalize(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(contents.encode("utf-8")).hexdigest()
