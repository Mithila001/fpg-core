"""Discoverable descriptions of the implemented AI communication operations."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class InputField:
    name: str
    accepted_types: tuple[str, ...]
    required: bool = False
    default: object = None
    selectors: tuple[str, ...] = ()
    maximum_items: int | None = None

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "name": self.name, "accepted_types": list(self.accepted_types),
            "required": self.required,
        }
        if not self.required:
            result["default"] = self.default
        if self.selectors:
            result["selectors"] = list(self.selectors)
        if self.maximum_items is not None:
            result["maximum_items"] = self.maximum_items
        return result


@dataclass(frozen=True, slots=True)
class Capability:
    id: str
    description: str
    purpose: str
    inputs: tuple[str, ...]
    output: str
    filters: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    input_fields: tuple[InputField, ...] = ()
    output_fields: tuple[str, ...] = ()
    resource_limits: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "id": self.id,
            "description": self.description,
            "purpose": self.purpose,
            "inputs": list(self.inputs),
            "output": self.output,
            "input_fields": [InputField("context", ("TaskContext",), required=True).to_dict(),
                             *[field.to_dict() for field in self.input_fields]],
            "output_fields": list(self.output_fields),
            "output_schema": {"type": "object", "properties": {
                name: {"type": value_type}
                for name, value_type in _OUTPUT_TYPES[self.id].items()
            }},
            "resource_limits": list(self.resource_limits),
        }
        if self.filters:
            result["filters"] = list(self.filters)
        if self.limitations:
            result["limitations"] = list(self.limitations)
        return result


CAPABILITIES = (
    Capability(
        "get_task_context",
        "Retrieve the resolved site, required room inventory, applicable foundational and critical requirements, essential opening requirements, and enabled quality objectives for the trusted task.",
        "Start candidate design. This is the compact task brief; retrieve focused rule, opening, dimension, or area details only when needed.",
        ("context_id (implicit trusted context)",),
        "site, required room inventory, mandatory restrictions, and quality objectives",
        limitations=("Does not establish complete-plan geometric feasibility.",),
    ),
    Capability(
        "get_architectural_rules",
        "Retrieve trusted rule definitions, applicability, classification, stage, and resolved settings for selected architectural rules.",
        "Answer a focused question when the task brief does not include a rule's detailed thresholds or room-specific settings.",
        ("context_id (implicit trusted context)",),
        "matching rule metadata and resolved trusted thresholds",
        filters=("rule_ids", "topics", "room_ids", "room_types", "classification"),
        limitations=("Selector collections are capped at 256 values.",),
    ),
    Capability(
        "get_quality_preferences",
        "Retrieve enabled quality preferences and resolved values for selected topics or rooms.",
        "Inspect preference details before refining functional quality; this does not change mandatory acceptance requirements.",
        ("context_id (implicit trusted context)",),
        "quality objectives with trusted preference values and applicability",
        filters=("topics", "room_ids", "room_types"),
    ),
    Capability(
        "get_candidate_format",
        "Retrieve accepted candidate JSON fields, structural examples, parser limits, and validation boundaries.",
        "Construct or check the shape of a candidate document. Use detailed mode only when parser edge cases matter.",
        ("context_id (implicit trusted context)",),
        "schema version, fields, limits, conventions, and structural examples",
        filters=("detail: compact or detailed",),
        limitations=("Examples describe structure and are not complete validated plans.",),
    ),
    Capability(
        "get_area_budget",
        "Compute required-room area demand against resolved buildable and occupied-area capacity.",
        "Check whether aggregate area demand can fit before spending effort on detailed placement; this is a necessary condition only.",
        ("context_id (implicit trusted context)",),
        "buildable area, effective capacity, requested-room totals and grouped demand",
        filters=("targets" ,),
        limitations=("Meeting the area condition does not prove geometric feasibility.",),
    ),
    Capability(
        "get_room_dimensions",
        "Find bounded rectangular dimension examples for a required room ID under its resolved area and usable-dimension constraints.",
        "Explore a room's isolated dimensional options. Select a room_id from the task brief; this does not establish fit with neighboring rooms or the site.",
        ("context_id (implicit trusted context)", "room_id"),
        "valid dimension examples or ranges and applicable nonrectangular conditions",
        filters=("fixed_width", "fixed_length", "target_area", "max_extent", "detail"),
        limitations=("Does not prove compatibility with a complete floor plan.",),
    ),
    Capability(
        "get_opening_requirements",
        "Retrieve resolved opening dimensions, role and kind compatibility, owner constraints, and applicable quality preferences.",
        "Check opening policy before placing doors or windows. Use role, kind, or room-type filters and detailed mode when resolution precedence matters.",
        ("context_id (implicit trusted context)",),
        "applicable opening kinds, roles, dimensions, privacy and ownership constraints",
        filters=("roles", "kinds", "room_types", "detail"),
        limitations=("Selector collections are capped at 256 values.", "Wall accommodation requires candidate geometry analysis."),
    ),
    Capability(
        "analyze_partial_candidate",
        "Measure submitted room geometry in an incomplete candidate.",
        "Inspect room dimensions, containment, overlaps, adjacency, provisional exterior exposure, and optionally remaining space.",
        ("candidate_document (Phase 1 candidate JSON shape)",),
        "submitted geometry measurements and explicit unavailable-completeness information",
        filters=("room_ids", "room_pairs", "topics", "include_remaining_space"),
        limitations=("Does not establish whole-plan validity, accessibility, quality, or room fit.", "Exterior exposure is provisional."),
    ),
    Capability(
        "get_opening_opportunities",
        "Find bounded candidate wall intervals for a requested opening.",
        "Identify geometric capacity and checked local restrictions before the consumer chooses an opening position.",
        ("candidate_document", "role", "optional kind, owner selector, and requested width"),
        "wall intervals, width constraints, feasible center interval when established, and assurance labels",
        filters=("role", "kind", "room_ids", "room_pairs", "width", "max_segments"),
        limitations=("An interval does not establish overall plan validity or navigable accessibility.",),
    ),
    Capability(
        "get_connectivity",
        "Analyze adjacency, declared openings, matched portals, reachability, and hallway clearance.",
        "Separate geometric contact from submitted and clearance-validated circulation relationships.",
        ("candidate_document",),
        "adjacency and opening connection status, reachability, hallway findings, and limitations",
        limitations=("Partial arrangements cannot establish permanent unreachability.", "Route evidence follows existing bounded evaluator calculations."),
    ),
    Capability(
        "evaluate_candidate",
        "Submit a complete candidate to the canonical V3 evaluator.",
        "Obtain authoritative mandatory validity and official quality scoring under this trusted context.",
        ("candidate_document",),
        "foundational, critical, and functional stage results; architectural acceptance; raw functional quality and combined final score with explicit semantics and availability; canonical provenance; and a retained evaluation_id",
        limitations=("The evaluator alone determines validity, findings, and official quality score.",),
    ),
    Capability(
        "get_evaluation_details",
        "Retrieve focused evidence from a retained evaluation snapshot.",
        "Inspect rule results, measurements, findings, and evidence without re-evaluating the candidate.",
        ("evaluation_id",),
        "matching stored evaluation evidence and provenance",
        filters=("rule_ids", "finding_refs", "room_ids", "opening_ids", "domains", "classification"),
        limitations=("Snapshots are in-process and bounded; expired references are unavailable.",),
    ),
)

_SHAPES = {
    "get_task_context": ((), ("site", "required_rooms", "auxiliary_rooms", "mandatory_requirements", "not_applicable_mandatory_rule_ids", "required_openings", "quality_preferences", "disabled_quality_preferences", "capability_catalogue", "candidate_format", "distinction"), ()),
    "get_architectural_rules": ((InputField("rule_ids", ("array<string>",), default=(), selectors=("rule_id",), maximum_items=256), InputField("topics", ("array<string>",), default=(), maximum_items=256), InputField("room_ids", ("array<string>",), default=(), selectors=("room_id",), maximum_items=256), InputField("room_types", ("array<string>",), default=(), maximum_items=256), InputField("classification", ("string", "null"), default=None)), ("rules",), ("selector_values:256",)),
    "get_quality_preferences": ((InputField("topics", ("array<string>",), default=(), maximum_items=256), InputField("room_ids", ("array<string>",), default=(), maximum_items=256), InputField("room_types", ("array<string>",), default=(), maximum_items=256)), ("rules",), ("selector_values:256",)),
    "get_candidate_format": ((InputField("detail", ("string",), default="compact"),), ("schema_version", "units", "coordinates", "limits", "candidate", "room", "opening", "examples", "validation", "parser_contract"), ()),
    "get_area_budget": ((InputField("targets", ("array<number>",), default=(), maximum_items=8),), ("units", "scope", "buildable_area", "configured_max_occupied_area", "effective_max_occupied_area", "aggregate_minimum_room_area", "aggregate_maximum_room_area", "by_room_type", "minimum_demand_share_of_available_capacity", "remaining_capacity_after_minimum_demand", "necessary_area_condition", "geometric_feasibility", "assumptions", "intermediate_area_targets"), ("targets:8",)),
    "get_room_dimensions": ((InputField("room_id", ("string",), required=True, selectors=("room_id",)), InputField("fixed_width", ("number", "null"), default=None), InputField("fixed_length", ("number", "null"), default=None), InputField("target_area", ("number", "null"), default=None), InputField("max_extent", ("object", "array<number,2>", "null"), default=None), InputField("detail", ("string",), default="compact")), ("room_id", "room_type", "size_category", "units", "trusted_area_range", "applicable_dimension_requirements", "valid_rectangular_combinations", "target_area_semantics", "general_requirements", "limitations", "target_area_differences", "optional_quality_preference", "search_result"), ("examples:8",)),
    "get_opening_requirements": ((InputField("roles", ("array<string>",), default=(), maximum_items=256), InputField("kinds", ("array<string>",), default=(), maximum_items=256), InputField("room_types", ("array<string>",), default=(), maximum_items=256), InputField("detail", ("string",), default="compact")), ("requirements",), ("selector_values:256",)),
    "analyze_partial_candidate": ((InputField("candidate_document", ("string", "Candidate"), required=True), InputField("room_ids", ("array<string>", "null"), default=None, selectors=("submitted_room_id",), maximum_items=128), InputField("room_pairs", ("array<array<string,2>>", "null"), default=None, selectors=("submitted_room_pair",), maximum_items=256), InputField("topics", ("array<string>", "null"), default=None, maximum_items=4), InputField("include_remaining_space", ("boolean",), default=False)), ("candidate_fingerprint", "candidate_reference", "submitted_room_ids", "selected_room_ids", "measurements", "relationships", "limitations"), ("room_ids:128", "room_pairs:256", "pair_checks:16384", "remaining_components:256")),
    "get_opening_opportunities": ((InputField("candidate_document", ("string",), required=True), InputField("role", ("string",), required=True), InputField("kind", ("string", "null"), default=None), InputField("room_ids", ("array<string>",), default=(), maximum_items=256), InputField("room_pairs", ("array<array<string,2>>",), default=(), maximum_items=256), InputField("width", ("number", "null"), default=None), InputField("max_segments", ("integer",), default=128)), ("candidate_fingerprint", "candidate_reference", "opportunities", "excluded_pairs", "truncated", "assurance"), ("max_segments:256",)),
    "get_connectivity": ((InputField("candidate_document", ("string",), required=True),), ("candidate_fingerprint", "candidate_reference", "adjacency", "opening_connections", "privacy_rule_status", "privacy_findings", "opening_rule_findings", "reachable_from_main_entrance", "unreachable_established", "no_route_in_submitted_openings", "undetermined_destinations", "destination_status", "missing_required_room_ids", "functional_accessibility", "route_evidence", "hallways", "assurance"), ()),
    "evaluate_candidate": ((InputField("candidate_document", ("string",), required=True),), ("evaluation_id", "candidate_fingerprint", "candidate_reference", "input_status", "execution_status", "validity", "acceptance_status", "evaluation", "quality", "provenance", "evaluator_version", "mandatory", "quality_deficiencies", "quality_deficiencies_omitted", "quality_errors", "details_reference", "limitations"), ()),
    "get_evaluation_details": ((InputField("evaluation_id", ("string",), required=True), InputField("rule_ids", ("array<string>",), default=(), maximum_items=256), InputField("finding_refs", ("array<string>",), default=(), maximum_items=256), InputField("room_ids", ("array<string>",), default=(), maximum_items=256), InputField("opening_ids", ("array<string>",), default=(), maximum_items=256), InputField("domains", ("array<string>",), default=(), maximum_items=256), InputField("classification", ("string", "null"), default=None)), ("evaluation_id", "reference_status", "evidence_available", "rules", "provenance"), ("selector_values:256",)),
}
_OUTPUT_TYPES = {
    "get_task_context": {"site": "object", "required_rooms": "array", "auxiliary_rooms": "object", "mandatory_requirements": "array", "not_applicable_mandatory_rule_ids": "array", "required_openings": "array", "quality_preferences": "array", "disabled_quality_preferences": "array", "capability_catalogue": "array", "candidate_format": "string", "distinction": "string"},
    "get_architectural_rules": {"rules": "array"},
    "get_quality_preferences": {"rules": "array"},
    "get_candidate_format": {"schema_version": "integer", "units": "object", "coordinates": "object", "limits": "object", "candidate": "object", "room": "object", "opening": "object", "examples": "object", "validation": "object", "parser_contract": "object"},
    "get_area_budget": {"units": "object", "scope": "string", "buildable_area": "number", "configured_max_occupied_area": "number", "effective_max_occupied_area": "number", "aggregate_minimum_room_area": "number", "aggregate_maximum_room_area": "number", "by_room_type": "array", "minimum_demand_share_of_available_capacity": "number", "remaining_capacity_after_minimum_demand": "number", "necessary_area_condition": "string", "geometric_feasibility": "string", "assumptions": "array", "intermediate_area_targets": "array"},
    "get_room_dimensions": {"room_id": "string", "room_type": "string", "size_category": "string", "units": "object", "trusted_area_range": "object", "applicable_dimension_requirements": "object", "valid_rectangular_combinations": "array", "target_area_semantics": "string", "general_requirements": "string", "limitations": "array", "target_area_differences": "array", "optional_quality_preference": "object", "search_result": "string"},
    "get_opening_requirements": {"requirements": "array"},
    "analyze_partial_candidate": {"candidate_fingerprint": "string", "candidate_reference": "string", "submitted_room_ids": "array", "selected_room_ids": "array", "measurements": "array", "relationships": "object", "limitations": "array"},
    "get_opening_opportunities": {"candidate_fingerprint": "string", "candidate_reference": "string", "opportunities": "array", "excluded_pairs": "array", "truncated": "boolean", "assurance": "string"},
    "get_connectivity": {"candidate_fingerprint": "string", "candidate_reference": "string", "adjacency": "array", "opening_connections": "array", "privacy_rule_status": "string", "privacy_findings": "array", "opening_rule_findings": "array", "reachable_from_main_entrance": "array", "unreachable_established": "array", "no_route_in_submitted_openings": "array", "undetermined_destinations": "array", "destination_status": "object", "missing_required_room_ids": "array", "functional_accessibility": "array", "route_evidence": "array", "hallways": "object", "assurance": "string"},
    "evaluate_candidate": {"evaluation_id": "string", "candidate_fingerprint": "string", "candidate_reference": "string", "input_status": "string", "execution_status": "string", "validity": "string", "acceptance_status": "string", "evaluation": "object", "quality": "object", "provenance": "object", "evaluator_version": "string", "mandatory": "object", "quality_deficiencies": "array", "quality_deficiencies_omitted": "integer", "quality_errors": "array", "details_reference": "object", "limitations": "array"},
    "get_evaluation_details": {"evaluation_id": "string", "reference_status": "string", "evidence_available": "boolean", "rules": "array", "provenance": "object"},
}
CAPABILITIES = tuple(
    replace(capability, input_fields=_SHAPES[capability.id][0],
            output_fields=_SHAPES[capability.id][1], resource_limits=_SHAPES[capability.id][2])
    for capability in CAPABILITIES
)
_BY_ID = {capability.id: capability for capability in CAPABILITIES}


def get_capabilities() -> tuple[Capability, ...]:
    """Return capabilities in stable order."""
    return CAPABILITIES


def get_capability(capability_id: str) -> Capability | None:
    """Return one advertised capability, or None when it is not implemented."""
    return _BY_ID.get(capability_id)


def capabilities_json() -> list[dict[str, object]]:
    return [capability.to_dict() for capability in CAPABILITIES]
