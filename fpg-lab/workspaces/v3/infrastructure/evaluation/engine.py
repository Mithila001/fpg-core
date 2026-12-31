"""Deterministic mandatory evaluator over trusted requirements and submitted geometry."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite

from shapely.geometry import Polygon
from shapely.ops import unary_union

from .aggregation import QUALITY_IDS, aggregate_quality
from .contracts import validate_candidate
from .domain import (
    Candidate,
    EvaluationResult,
    ExecutionOptions,
    Policy,
    Provenance,
    Requirements,
    RoomType,
    RuleResult,
    fingerprint,
    freeze,
)
from .policy import validate_requirements
from .mandatory.common import _rr
from .mandatory.inventory import _evaluate_inventory
from .mandatory.geometry import _evaluate_geometry
from .mandatory.dimensions import _mandatory_room_sizes
from .mandatory.openings import _opening_checks
from .mandatory.circulation import _routing_checks, _service_route_facts
from .mandatory.footprint import evaluate_footprint
from .mandatory.exposure import evaluate_exposure
from .spatial_analysis.geometry import _room_shapes, _recess_result

EVALUATOR_VERSION = "2.1"

MANDATORY = (
    "CT-01", "IN-01", "IN-02", "IN-03", "GE-01", "GE-02", "GE-03", "GE-04", "GE-05",
    "DM-01", "DM-02", "DM-03", "DM-04", "FP-01", "FP-02", "UT-01", "EX-01", "EX-02",
    "OP-01", "OP-02", "OP-03", "OP-04", "OP-05", "OP-06", "OP-07", "CI-01", "CI-02",
    "CI-03", "CI-04", "CI-05",
)
OWNER = {
    **dict.fromkeys(("CT-01",), "contracts"),
    **dict.fromkeys(("IN-01", "IN-02", "IN-03"), "inventory"),
    **dict.fromkeys(("GE-01", "GE-02", "GE-03", "GE-04", "GE-05", "FP-01", "FP-02", "UT-01", "EX-01", "EX-02"), "spatial_analysis"),
    **dict.fromkeys(("DM-01", "DM-02", "DM-03", "DM-04"), "room_dimensions"),
    **dict.fromkeys(("OP-01", "OP-02", "OP-03", "OP-04", "OP-05", "OP-06", "OP-07"), "openings"),
    **dict.fromkeys(("CI-01", "CI-02", "CI-03", "CI-04", "CI-05"), "circulation"),
}
assert set(OWNER) == set(MANDATORY)


@dataclass(frozen=True, slots=True)
class RuleDefinition:
    id: str
    evaluator_id: str
    mandatory: bool = True


RULE_REGISTRY = {rule_id: RuleDefinition(rule_id, OWNER[rule_id]) for rule_id in MANDATORY}
assert tuple(RULE_REGISTRY) == MANDATORY

QUALITY_OWNER = {
    **dict.fromkeys(("SH-01", "SH-02", "SH-03", "SH-04", "SI-01", "SI-02", "SI-03"), "shape_sizing"),
    **dict.fromkeys(("FP-03", "FP-04", "FP-05", "UT-02", "UT-03"), "footprint_utilization"),
    **dict.fromkeys(("EX-03", "PL-01", "PL-02", "PL-03", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12"), "exposure_openings"),
    **dict.fromkeys(("CI-06", "CI-07", "CI-08", "RE-01", "RE-02", "RE-03"), "circulation_relationships"),
}
QUALITY_REGISTRY = {rule_id: RuleDefinition(rule_id, QUALITY_OWNER[rule_id], mandatory=False) for rule_id in QUALITY_IDS}
assert set(QUALITY_OWNER) == set(QUALITY_IDS) == set(QUALITY_REGISTRY)




















def evaluate(candidate: Candidate, requirements: Requirements, *, policy: Policy, options: ExecutionOptions | None = None) -> EvaluationResult:
    """Evaluate typed, trusted inputs; candidate geometry is never modified."""
    options = options or ExecutionOptions()
    if options.detail_level not in {"detailed", "compact"}:
        raise ValueError("execution detail_level must be 'detailed' or 'compact'")
    validate_candidate(candidate)
    validate_requirements(requirements, policy)
    candidate = Candidate(
        tuple(sorted(candidate.rooms, key=lambda room: room.id)),
        tuple(sorted(candidate.openings, key=lambda opening: opening.id)),
    )
    requirements = replace(
        requirements,
        rooms=tuple(sorted(requirements.rooms, key=lambda room: room.id)),
        required_openings=tuple(sorted(requirements.required_openings)),
    )
    shapes = _room_shapes(candidate)
    inventory = _evaluate_inventory(candidate, requirements)
    geometry, valid, buildable, _ = _evaluate_geometry(candidate, requirements, shapes, policy)
    openings, matched = _opening_checks(candidate, requirements, policy, valid)
    from .spatial_analysis.hallways import analyze_hallways
    hallways = analyze_hallways(candidate, valid, matched, policy)
    dimensions = _mandatory_room_sizes(candidate, requirements, policy, valid, hallways)
    circulation, navigation_facts = _routing_checks(candidate, requirements, policy, valid, matched, hallways, with_facts=True)
    results = inventory + geometry + dimensions + openings + circulation
    by_id = {item.rule_id: item for item in results}
    by_id["CT-01"] = _rr("CT-01")
    footprint = unary_union(list(valid.values())) if valid else Polygon()
    by_id.update(evaluate_footprint(requirements, policy, valid, footprint))
    by_id.update(evaluate_exposure(requirements, policy, valid, footprint))
    ordered = tuple(by_id[rule_id] for rule_id in MANDATORY)
    findings = tuple(finding for item in ordered for finding in item.findings)
    if any(item.status == "fail" for item in ordered):
        validity = "invalid"
    elif any(item.status in {"undetermined", "error", "blocked"} for item in ordered):
        validity = "undetermined"
    else:
        validity = "valid"
    measurements = {
        "room_areas": {key: shape.area for key, shape in sorted(valid.items())},
        "occupied_area": footprint.area if not footprint.is_empty else 0,
        "footprint_perimeter": footprint.length if not footprint.is_empty else 0,
        "living_area": sum(valid[room.id].area for room in candidate.rooms if room.id in valid and room.type == RoomType.LIVING_ROOM),
        "hallway_area": sum(valid[room.id].area for room in candidate.rooms if room.id in valid and room.type == RoomType.HALLWAY),
        "buildable_area": buildable.area,
        "utilization": footprint.intersection(buildable).area / buildable.area if buildable.area else None,
    }
    from .evaluators import (
        circulation_relationships,
        exposure_openings,
        footprint_utilization,
        shape_sizing,
    )

    quality_policy = policy.data["scoring"]["rules"]
    evaluator_results = []
    evaluator_groups = (
        (shape_sizing.evaluate, ("SH-01", "SH-02", "SH-03", "SH-04", "SI-01", "SI-02", "SI-03"), (candidate, requirements, policy)),
        (footprint_utilization.evaluate, ("FP-03", "FP-04", "FP-05", "UT-02", "UT-03"), (candidate, requirements, policy),
         {"footprint": footprint if len(valid) == len(candidate.rooms) else None,
          "recess": by_id["FP-02"] if len(valid) == len(candidate.rooms) else None}),
        (exposure_openings.evaluate, ("EX-03", "PL-01", "PL-02", "PL-03", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12"), (candidate, requirements, policy), {"matched_ids": matched, "navigation": navigation_facts}),
        (circulation_relationships.evaluate, ("CI-06", "CI-07", "CI-08", "RE-01", "RE-02", "RE-03"), (candidate, requirements, policy), {"matched": matched, "navigation": navigation_facts}),
    )
    for group in evaluator_groups:
        evaluator, owned_ids, arguments = group[:3]
        kwargs = group[3] if len(group) == 4 else {}
        active_ids = [rule_id for rule_id in owned_ids if quality_policy[rule_id]["enabled"]]
        if not active_ids:
            evaluator_results.extend(RuleResult(rule_id, "disabled", reason="disabled by trusted policy", applicability="disabled") for rule_id in owned_ids)
            continue
        if evaluator is exposure_openings.evaluate:
            kwargs["service_route_facts"] = _service_route_facts(candidate, matched, navigation_facts, policy)
        try:
            evaluator_results.extend(evaluator(*arguments, **kwargs))
        except Exception as exc:
            evaluator_results.extend(RuleResult(rule_id, "error", reason=f"quality evaluator error: {exc}", applicability="unknown") for rule_id in owned_ids)
    by_quality = {}
    duplicates = set()
    for item in evaluator_results:
        if item.rule_id in by_quality:
            duplicates.add(item.rule_id)
        by_quality[item.rule_id] = item
    quality_rules = []
    for rule_id in QUALITY_IDS:
        result = by_quality.get(rule_id)
        if result is None or rule_id in duplicates:
            result = RuleResult(rule_id, "error", reason="quality rule registry is missing or duplicates this rule", applicability="unknown")
        settings = quality_policy[rule_id]
        if not settings["enabled"]:
            result = RuleResult(rule_id, "disabled", result.findings, result.measurements,
                                "disabled by trusted policy", "disabled", None)
        elif result.status == "measured" and (
            result.raw_score is None or not isinstance(result.raw_score, (int, float))
            or not isfinite(result.raw_score) or not 0 <= result.raw_score <= 100
        ):
            result = RuleResult(rule_id, "error", result.findings, result.measurements,
                                "quality evaluator returned a non-finite or out-of-range score", result.applicability, None)
        quality_rules.append(result)
    quality_rules = tuple(quality_rules)
    quality = aggregate_quality(quality_rules, policy, validity)
    measurements["quality_score"] = quality["quality_score"]
    measurements["quality_contributions"] = quality["contributions"]
    measurements["quality_rule_measurements"] = freeze({item.rule_id: item.measurements for item in quality_rules})
    return EvaluationResult(
        validity,
        ordered,
        findings,
        freeze(measurements),
        policy.fingerprint,
        Provenance(EVALUATOR_VERSION, fingerprint(candidate), fingerprint(requirements), policy.fingerprint),
        quality["quality_status"],
        quality["quality_score"],
        quality_rules,
        quality["domain_scores"],
        quality["domain_weights"],
        quality["coverage"],
    )
