"""Discoverable descriptions of the implemented AI communication operations."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Capability:
    id: str
    description: str
    purpose: str
    inputs: tuple[str, ...]
    output: str
    filters: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "id": self.id,
            "description": self.description,
            "purpose": self.purpose,
            "inputs": list(self.inputs),
            "output": self.output,
        }
        if self.filters:
            result["filters"] = list(self.filters)
        if self.limitations:
            result["limitations"] = list(self.limitations)
        return result


CAPABILITIES = (
    Capability(
        "get_task_context",
        "Retrieve the essential information for the trusted design task.",
        "Begin a design using the active requirements, site boundary and applicable guidance.",
        ("context_id (implicit trusted context)",),
        "site, required room inventory, mandatory restrictions, and quality objectives",
        limitations=("Does not establish complete-plan geometric feasibility.",),
    ),
    Capability(
        "get_architectural_rules",
        "Retrieve applicable mandatory rules or quality preferences.",
        "Answer a focused question about a rule, room or architectural topic.",
        ("context_id (implicit trusted context)",),
        "matching rule metadata and resolved trusted thresholds",
        filters=("rule_ids", "topics", "room_ids", "room_types", "classification"),
        limitations=("Selector collections are capped at 256 values.",),
    ),
    Capability(
        "get_quality_preferences",
        "Retrieve applicable architectural quality preferences.",
        "Understand preferred relationships and measurable quality objectives.",
        ("context_id (implicit trusted context)",),
        "quality objectives with trusted preference values and applicability",
        filters=("topics", "room_ids", "room_types"),
    ),
    Capability(
        "get_candidate_format",
        "Retrieve the accepted candidate JSON structure and examples.",
        "Construct a candidate document accepted by the V3 parser.",
        ("context_id (implicit trusted context)",),
        "schema version, fields, limits, conventions, and structural examples",
        limitations=("Examples describe structure and are not complete validated plans.",),
    ),
    Capability(
        "get_area_budget",
        "Compute requested room area demand against buildable capacity.",
        "Check the necessary area-capacity condition before arranging rooms.",
        ("context_id (implicit trusted context)",),
        "buildable area, effective capacity, requested-room totals and grouped demand",
        filters=("targets" ,),
        limitations=("Meeting the area condition does not prove geometric feasibility.",),
    ),
    Capability(
        "get_room_dimensions",
        "Find compact rectangular dimension examples for a required room.",
        "Explore dimensions satisfying that room's isolated trusted size conditions.",
        ("context_id (implicit trusted context)", "room_id"),
        "valid dimension examples or ranges and applicable nonrectangular conditions",
        filters=("fixed_width", "fixed_length", "target_area", "max_extent", "detail"),
        limitations=("Does not prove compatibility with a complete floor plan.",),
    ),
    Capability(
        "get_opening_requirements",
        "Retrieve trusted opening dimensions and compatibility rules.",
        "Choose an opening kind, role and ownership consistent with active policy.",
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
        "compact AI feedback, canonical provenance, and a retained evaluation_id",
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

_BY_ID = {capability.id: capability for capability in CAPABILITIES}


def get_capabilities() -> tuple[Capability, ...]:
    """Return capabilities in stable order."""
    return CAPABILITIES


def get_capability(capability_id: str) -> Capability | None:
    """Return one advertised capability, or None when it is not implemented."""
    return _BY_ID.get(capability_id)


def capabilities_json() -> list[dict[str, object]]:
    return [capability.to_dict() for capability in CAPABILITIES]
