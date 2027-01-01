"""Versioned, transport-independent response contracts for AI capabilities."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from types import MappingProxyType
from typing import Any, Generic, TypeVar, TypedDict
from decimal import Decimal


SCHEMA_VERSION = 1
T = TypeVar("T")


class TaskContextData(TypedDict, total=False):
    site: dict[str, Any]
    required_rooms: list[dict[str, Any]]
    auxiliary_rooms: dict[str, Any]
    mandatory_requirements: list[dict[str, Any]]
    not_applicable_mandatory_rule_ids: list[str]
    required_openings: list[dict[str, Any]]
    resolved_mandatory_constraints: dict[str, Any]
    quality_preferences: list[dict[str, Any]]
    disabled_quality_preferences: list[str]
    capability_catalogue: list[str]
    candidate_format: str
    distinction: str


class RuleListData(TypedDict):
    rules: list[dict[str, Any]]


class CandidateFormatData(TypedDict, total=False):
    schema_version: int
    units: dict[str, Any]
    coordinates: dict[str, Any]
    candidate: dict[str, Any]
    room: dict[str, Any]
    opening: dict[str, Any]
    fields: dict[str, Any]
    limits: dict[str, Any]
    conventions: list[str]
    examples: dict[str, Any]
    validation: dict[str, Any]
    parser_contract: dict[str, Any]


class AreaBudgetData(TypedDict, total=False):
    units: dict[str, str]
    scope: str
    buildable_area: Decimal
    configured_max_occupied_area: Decimal
    effective_max_occupied_area: Decimal
    aggregate_minimum_room_area: Decimal
    aggregate_maximum_room_area: Decimal
    by_room_type: list[dict[str, Any]]
    minimum_demand_share_of_available_capacity: Decimal | None
    remaining_capacity_after_minimum_demand: Decimal
    necessary_area_condition: str
    geometric_feasibility: str
    assumptions: list[str]
    intermediate_area_targets: list[dict[str, Decimal]]


class RoomDimensionsData(TypedDict, total=False):
    room_id: str
    room_type: str
    size_category: str
    units: dict[str, str]
    trusted_area_range: dict[str, Decimal]
    applicable_dimension_requirements: dict[str, Any]
    valid_rectangular_combinations: list[dict[str, Decimal]]
    target_area_semantics: str
    target_area_differences: list[dict[str, Decimal]]
    optional_quality_preference: dict[str, Any]
    general_requirements: str
    limitations: list[str]
    search_result: str


class OpeningRequirementsData(TypedDict):
    requirements: list[dict[str, Any]]


class PartialCandidateData(TypedDict, total=False):
    candidate_fingerprint: str
    candidate_reference: str
    submitted_room_ids: list[str]
    selected_room_ids: list[str]
    measurements: list[dict[str, Any]]
    relationships: dict[str, Any]
    limitations: list[str]


class OpeningOpportunitiesData(TypedDict, total=False):
    candidate_fingerprint: str
    candidate_reference: str
    opportunities: list[dict[str, Any]]
    excluded_pairs: list[dict[str, Any]]
    truncated: bool
    assurance: str


class ConnectivityData(TypedDict, total=False):
    candidate_fingerprint: str
    candidate_reference: str
    adjacency: list[dict[str, Any]]
    opening_connections: list[dict[str, Any]]
    privacy_rule_status: str
    privacy_findings: list[dict[str, Any]]
    opening_rule_findings: list[dict[str, Any]]
    reachable_from_main_entrance: list[str]
    unreachable_established: list[str]
    no_route_in_submitted_openings: list[str]
    undetermined_destinations: list[str]
    missing_required_room_ids: list[str]
    destination_status: dict[str, str]
    functional_accessibility: list[dict[str, Any]]
    route_evidence: list[dict[str, Any]]
    hallways: dict[str, Any]
    assurance: str


class EvaluationStageData(TypedDict, total=False):
    status: str
    results: list[dict[str, Any]]
    reason: str | None
    score: float | None
    coverage: Any


class EvaluationScoresData(TypedDict, total=False):
    foundational: EvaluationStageData | None
    critical: EvaluationStageData | None
    functional: EvaluationStageData | None
    critical_satisfaction: float | None
    critical_score_ceiling: float | None
    raw_functional_score: float | None
    final_score: float | None
    final_score_availability: str
    final_score_semantics: str


class FunctionalQualityData(TypedDict, total=False):
    status: str
    score: float | None
    score_semantics: str
    score_availability: str
    diagnostic_only: bool
    diagnostics_basis: str
    coverage: Any
    categories: dict[str, dict[str, Any]]
    unavailable_rule_counts: dict[str, int]


class EvaluationFeedbackData(TypedDict, total=False):
    evaluation_id: str
    candidate_fingerprint: str
    candidate_reference: str
    input_status: str
    execution_status: str
    validity: str
    acceptance_status: str
    evaluation: EvaluationScoresData
    quality: FunctionalQualityData
    provenance: dict[str, Any]
    evaluator_version: str
    mandatory: dict[str, Any]
    quality_deficiencies: list[dict[str, Any]]
    quality_deficiencies_omitted: int
    quality_errors: list[dict[str, Any]]
    details_reference: dict[str, str]
    limitations: list[str]


class EvaluationDetailsData(TypedDict, total=False):
    evaluation_id: str
    reference_status: str
    evidence_available: bool
    unknown_selectors: list[str]
    rules: list[dict[str, Any]]
    provenance: dict[str, Any]


class OperationStatus(StrEnum):
    OK = "ok"
    INVALID_INPUT = "invalid_input"
    UNAVAILABLE = "unavailable"
    PARTIAL = "partial"
    RESOURCE_LIMIT = "resource_limit"
    INTERNAL_ERROR = "internal_error"


@dataclass(frozen=True, slots=True)
class CommunicationError:
    code: str
    message: str
    fields: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Response(Generic[T]):
    capability: str
    context_id: str
    status: OperationStatus
    data: T | None = None
    limitations: tuple[str, ...] = ()
    error: CommunicationError | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.capability or not self.context_id:
            raise ValueError("responses require a capability and trusted context identifier")
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"unsupported communication schema version: {self.schema_version}")
        failed = self.status in {
            OperationStatus.INVALID_INPUT,
            OperationStatus.RESOURCE_LIMIT,
            OperationStatus.INTERNAL_ERROR,
        }
        if failed != (self.error is not None):
            raise ValueError("failed responses require one structured error; successful responses omit it")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe public representation with omitted optional fields."""
        result: dict[str, Any] = {
            "schema_version": self.schema_version,
            "capability": self.capability,
            "context_id": self.context_id,
            "status": self.status.value,
        }
        if self.data is not None:
            result["data"] = _json_value(self.data)
        if self.limitations:
            result["limitations"] = list(self.limitations)
        if self.error is not None:
            error = {"code": self.error.code, "message": self.error.message}
            if self.error.fields:
                error["fields"] = list(self.error.fields)
            result["error"] = error
        return result


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError("public responses cannot contain non-finite numbers")
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("public responses cannot contain non-finite numbers")
        return float(value)
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, MappingProxyType):
        value = dict(value)
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("public response object keys must be strings")
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if hasattr(value, "__dataclass_fields__"):
        return {
            key: _json_value(getattr(value, key))
            for key in value.__dataclass_fields__
        }
    raise TypeError(f"unsupported public response value: {type(value).__name__}")
