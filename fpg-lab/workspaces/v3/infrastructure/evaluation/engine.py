"""Deterministic mandatory evaluator over trusted requirements and submitted geometry."""

from __future__ import annotations

from dataclasses import replace
from math import isfinite

from .aggregation import aggregate_quality
from .rule_registry import CRITICAL_IDS, FOUNDATIONAL_IDS, MANDATORY, OWNER, QUALITY_IDS, QUALITY_OWNER, RULE_REGISTRY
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
    StageResult,
    canonical_candidate,
    fingerprint,
    freeze,
)
from .policy import validate_requirements
from .mandatory.common import _rr
from .mandatory.inventory import _evaluate_inventory, _evaluate_ensuite_limit
from .mandatory.geometry import _evaluate_geometry
from .mandatory.dimensions import _mandatory_room_sizes
from .mandatory.openings import _opening_checks
from .mandatory.circulation import _routing_checks
from .mandatory.footprint import evaluate_footprint
from .mandatory.exposure import evaluate_exposure
from .spatial_analysis.geometry import _room_shapes, _recess_result
from .spatial_analysis.footprint import analyze_footprint
from .spatial_analysis.rooms import analyze_rooms
from .spatial_analysis.exposure import analyze_exposure
from .spatial_analysis.opening_geometry import analyze_openings

EVALUATOR_VERSION = "3.2"
QUALITY_REGISTRY = {rule_id: RULE_REGISTRY[rule_id] for rule_id in QUALITY_IDS}


def _collect_results(results, expected):
    """Reject duplicate or misowned evaluator output instead of losing evidence."""
    collected = {}
    for item in results:
        if item.rule_id not in expected:
            raise ValueError(f"unexpected evaluator result: {item.rule_id}")
        if item.rule_id in collected:
            raise ValueError(f"duplicate evaluator result: {item.rule_id}")
        collected[item.rule_id] = item
    return collected


def evaluate(candidate: Candidate, requirements: Requirements, *, policy: Policy, options: ExecutionOptions | None = None) -> EvaluationResult:
    """Run validation, acceptability and quality in strict gated order."""
    options = options or ExecutionOptions()
    if options.detail_level not in {"detailed", "compact"}:
        raise ValueError("execution detail_level must be 'detailed' or 'compact'")
    validate_candidate(candidate)
    validate_requirements(requirements, policy)
    candidate = canonical_candidate(candidate)
    requirements = replace(requirements, rooms=tuple(sorted(requirements.rooms, key=lambda room: room.id)),
                           required_openings=tuple(sorted(requirements.required_openings)))
    shapes = _room_shapes(candidate)
    inventory = _evaluate_inventory(candidate, requirements)
    geometry, valid, buildable, _ = _evaluate_geometry(candidate, requirements, shapes, policy, stage="foundational")
    openings, matched = _opening_checks(candidate, requirements, policy, valid, stage="foundational")
    for items, owner in ((inventory, "inventory"), (geometry, "spatial_analysis"), (openings, "openings")):
        _collect_results(items, {rule_id for rule_id in FOUNDATIONAL_IDS if OWNER[rule_id] == owner})
    foundational_by_id = _collect_results((*inventory, *geometry, *openings), FOUNDATIONAL_IDS)
    foundational_by_id["CT-01"] = _rr("CT-01")

    def tagged(item):
        rule = RULE_REGISTRY[item.rule_id]
        return replace(item, stage=rule.stage, category=rule.category, rule_name=rule.name)

    foundation = tuple(tagged(foundational_by_id[rule_id]) for rule_id in MANDATORY if rule_id in FOUNDATIONAL_IDS)
    foundation_bad = any(item.status != "pass" for item in foundation)
    foundation_status = "fail" if any(item.status == "fail" for item in foundation) else ("blocked" if foundation_bad else "pass")
    all_by_id = dict(foundational_by_id)
    critical_reason = "foundational validation did not establish candidate validity"
    critical_status = "skipped"
    critical_satisfaction = None
    quality_score = None
    final_score = None
    quality_status = "skipped_by_foundation"
    quality_rules = tuple(tagged(RuleResult(rule_id, "skipped", reason=critical_reason, applicability="skipped")) for rule_id in QUALITY_IDS)
    domain_scores = domain_weights = coverage = None
    measurements = {"quality_score": None}
    critical_results: tuple[RuleResult, ...] = tuple(
        tagged(RuleResult(rule_id, "skipped", reason=critical_reason, applicability="skipped"))
        for rule_id in CRITICAL_IDS
    )
    functional_stage = StageResult("skipped", quality_rules, critical_reason)
    critical_stage = StageResult("skipped", critical_results, critical_reason)

    if not foundation_bad:
        from .spatial_analysis.hallways import analyze_hallways
        room_analysis = analyze_rooms(valid)
        hallways = analyze_hallways(candidate, valid, matched, policy)
        dimensions = _mandatory_room_sizes(candidate, requirements, policy, valid, hallways, room_analysis)
        circulation, navigation_facts = _routing_checks(candidate, requirements, policy, valid, matched, hallways, with_facts=True)
        opening_analysis = analyze_openings(candidate, valid, matched,
                                            navigation_facts["navigable_openings"],
                                            float(policy.data["numeric"]["distance_uncertainty"]))
        footprint_analysis = analyze_footprint(valid, requirements.front)
        critical_geometry, _, _, _ = _evaluate_geometry(candidate, requirements, shapes, policy, stage="critical", footprint_analysis=footprint_analysis)
        critical_openings, matched = _opening_checks(candidate, requirements, policy, valid, stage="critical", opening_analysis=opening_analysis)
        footprint = footprint_analysis.occupied
        exposure_analysis = analyze_exposure(valid, footprint, requirements.front, buildable)
        for items, owner in ((critical_geometry, "spatial_analysis"), (dimensions, "room_dimensions"),
                             (critical_openings, "openings"), (circulation, "circulation")):
            _collect_results(items, {rule_id for rule_id in CRITICAL_IDS if OWNER[rule_id] == owner})
        critical_items = (*critical_geometry, *dimensions, *critical_openings, *circulation,
                          *evaluate_footprint(requirements, policy, valid, footprint).values(),
                          *evaluate_exposure(requirements, policy, valid, footprint, exposure_analysis).values(),
                          *_evaluate_ensuite_limit(candidate, policy))
        critical_by_id = {**all_by_id, **_collect_results(critical_items, CRITICAL_IDS)}
        critical_results = tuple(tagged(critical_by_id.get(rule_id, RuleResult(rule_id, "error", reason="critical rule missing from registry execution", applicability="unknown"))) for rule_id in CRITICAL_IDS)
        applicable = [item for item in critical_results if item.status != "not_applicable" and item.status != "disabled"]
        inconclusive = any(item.status not in {"pass", "fail"} or (item.measurements is not None and item.measurements.get("analysis_complete") is False) for item in applicable)
        critical_failed = any(item.status == "fail" for item in applicable)
        if critical_failed and inconclusive:
            critical_status = "fail"
            critical_reason = "critical requirements failed and other evidence is incomplete"
        elif inconclusive or not applicable:
            critical_status = "blocked"
            critical_reason = "one or more applicable critical requirements are inconclusive" if applicable else "no critical requirement established applicability"
        elif critical_failed:
            critical_status = "fail"
            critical_reason = "one or more applicable critical requirements failed"
            weights = policy.data["evaluation"]["critical_weights"]
            denominator = sum(weights[item.rule_id] for item in applicable)
            critical_satisfaction = (sum(weights[item.rule_id] for item in applicable if item.status == "pass") / denominator) if denominator else None
            ceiling = policy.data["evaluation"]["critical_score_ceiling"]
            final_score = ceiling * critical_satisfaction if critical_satisfaction is not None else None
        else:
            critical_status = "pass"
            weights = policy.data["evaluation"]["critical_weights"]
            denominator = sum(weights[item.rule_id] for item in applicable)
            critical_satisfaction = (sum(weights[item.rule_id] for item in applicable if item.status == "pass") / denominator) if denominator else None
        critical_stage = StageResult(critical_status, critical_results, critical_reason if critical_status != "pass" else None,
                                     critical_satisfaction, freeze({"evaluated": len(applicable), "total": len(CRITICAL_IDS)}))
        all_by_id.update({item.rule_id: item for item in critical_results})
        measurements = {
            "quality_score": None,
            "room_areas": {key: shape.area for key, shape in sorted(valid.items())},
            "room_geometry": {
                key: {"area": item.area, "perimeter": item.perimeter, "bounds": item.bounds,
                      "wall_segments": tuple(tuple(tuple(map(float, point)) for point in wall.coords) for wall in item.wall_segments)}
                for key, item in sorted(room_analysis.items())
            },
            "occupied_area": footprint.area if not footprint.is_empty else 0,
            "footprint_perimeter": footprint.length if not footprint.is_empty else 0,
            "footprint_components": len(footprint_analysis.components),
            "footprint_bounds": footprint_analysis.bounds,
            "frontmost_extent": footprint_analysis.frontmost,
            "rearmost_extent": footprint_analysis.rearmost,
            "footprint_turn_count": footprint_analysis.turn_count,
            "footprint_compactness": footprint_analysis.compactness,
            "footprint_perimeter_segments": footprint_analysis.perimeter_segments,
            "enclosed_void_area": footprint_analysis.enclosed_void_area,
            "shared_room_boundaries": footprint_analysis.shared_boundaries,
            "shared_room_boundary_segments": footprint_analysis.shared_boundary_geometry,
            "footprint_exterior_boundary": tuple(tuple(tuple(map(float, point)) for point in line.coords)
                                                  for line in ((footprint_analysis.exterior_boundary,)
                                                               if footprint_analysis.exterior_boundary.geom_type == "LineString"
                                                               else footprint_analysis.exterior_boundary.geoms)),
            "enclosed_boundary_rings": tuple(tuple(tuple(map(float, point)) for point in line.coords)
                                             for line in footprint_analysis.enclosed_boundaries),
            "room_exposure": {
                key: {"total_exterior_length": item.total_length, "longest_continuous_span": item.longest_span,
                      "directional_exposure": item.directional, "directional_longest_span": item.directional_longest,
                      "front_setback": item.front_setback, "rear_setback": item.rear_setback,
                      "site_front_setback": item.site_front_setback, "rear_area_fraction": item.rear_area_fraction,
                      "opening_ids": tuple(opening.id for opening in candidate.openings if key in opening.rooms)}
                for key, item in sorted(exposure_analysis.items())
            },
            "openings": tuple({"opening_id": item.opening_id, "length": item.length,
                               "orientation": item.orientation, "owners": item.owners,
                               "wall_association": item.wall_association, "wall_runs": item.wall_runs,
                               "endpoint_clearances": item.endpoint_clearances,
                               "minimum_end_clearance": item.minimum_end_clearance,
                               "remaining_wall_segments": item.remaining_wall_segments,
                               "remaining_contiguous_length": item.remaining_contiguous_length,
                               "pedestrian_portal_eligible": item.pedestrian_portal_eligible}
                              for item in opening_analysis.openings),
            "opening_overlaps": opening_analysis.overlaps,
            "living_area": sum(valid[room.id].area for room in candidate.rooms if room.id in valid and room.type == RoomType.LIVING_ROOM),
            "hallway_area": sum(valid[room.id].area for room in candidate.rooms if room.id in valid and room.type == RoomType.HALLWAY),
            "buildable_area": buildable.area,
            "utilization": footprint.intersection(buildable).area / buildable.area if buildable.area else None,
        }
        if critical_status == "pass":
            from .evaluators import circulation_relationships, exposure_openings, footprint_utilization, shape_sizing
            quality_policy = policy.data["scoring"]["rules"]
            evaluator_results = []
            groups = (
                (shape_sizing.evaluate, ("SH-01", "SH-02", "SH-03", "SH-04", "SI-01", "SI-02", "SI-03"), (candidate, requirements, policy), {"room_analysis": room_analysis}),
                (footprint_utilization.evaluate, ("FP-03", "FP-04", "FP-05", "UT-02", "UT-03"), (candidate, requirements, policy), {"footprint": footprint, "footprint_analysis": footprint_analysis, "recess": all_by_id.get("FP-02")}),
                (exposure_openings.evaluate, ("EX-03", "PL-01", "PL-02", "EX-04", "EX-05", "EX-06", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12"), (candidate, requirements, policy), {"matched_ids": matched, "navigation": navigation_facts, "exposure_analysis": exposure_analysis, "opening_analysis": opening_analysis, "shapes": valid, "footprint": footprint}),
                (circulation_relationships.evaluate, ("CI-06", "CI-07", "CI-08", "CI-09", "RE-01", "RE-02", "RE-03"), (candidate, requirements, policy), {"matched": matched, "navigation": navigation_facts}),
            )
            for evaluator, ids, args, kwargs in groups:
                active = [rid for rid in ids if quality_policy[rid]["enabled"]]
                if not active:
                    evaluator_results.extend(RuleResult(rid, "disabled", reason="disabled by trusted policy", applicability="disabled") for rid in ids)
                    continue
                try:
                    output = evaluator(*args, **kwargs)
                except Exception as exc:
                    output = tuple(RuleResult(rid, "error", reason=f"quality evaluator error: {exc}", applicability="unknown") for rid in ids)
                _collect_results(output, ids)
                evaluator_results.extend(output)
            by_quality = _collect_results(evaluator_results, QUALITY_IDS)
            for rule_id in QUALITY_IDS:
                item = by_quality.get(rule_id)
                settings = quality_policy[rule_id]
                if item is None:
                    item = RuleResult(rule_id, "error", reason="quality rule missing from evaluator", applicability="unknown")
                if not settings["enabled"]:
                    item = RuleResult(rule_id, "disabled", item.findings, item.measurements, "disabled by trusted policy", "disabled")
                if item.status == "measured" and (item.raw_score is None or (isinstance(item.raw_score, bool) or not isinstance(item.raw_score, (int, float))) or not isfinite(item.raw_score) or not 0 <= item.raw_score <= 100):
                    item = RuleResult(rule_id, "error", item.findings, item.measurements, "invalid functional score", item.applicability)
                all_by_id[rule_id] = tagged(item)
            quality_rules = tuple(all_by_id[rid] for rid in QUALITY_IDS)
            quality = aggregate_quality(quality_rules, policy, "valid")
            quality_score = quality["quality_score"]
            quality_status = quality["quality_status"]
            domain_scores, domain_weights, coverage = quality["domain_scores"], quality["domain_weights"], quality["coverage"]
            measurements["quality_score"] = quality_score
            measurements["quality_contributions"] = quality["contributions"]
            measurements["quality_rule_measurements"] = freeze({item.rule_id: item.measurements for item in quality_rules})
            if quality_score is not None:
                ceiling = policy.data["evaluation"]["critical_score_ceiling"]
                final_score = ceiling + (100 - ceiling) * quality_score / 100
            if quality_status == "not_scored":
                functional_stage = StageResult("not_scored", quality_rules, "no functional scoring requirements are active", None, coverage)
            else:
                functional_stage = StageResult("measured" if quality_score is not None else "blocked", quality_rules,
                                               None if quality_score is not None else "functional scoring coverage is incomplete or unavailable",
                                               quality_score, coverage)
        else:
            reason = "critical evaluation did not establish acceptance"
            quality_status = "skipped_by_critical"
            quality_rules = tuple(tagged(RuleResult(rid, "skipped", reason=reason, applicability="skipped")) for rid in QUALITY_IDS)
            functional_stage = StageResult("skipped", quality_rules, reason)

    ordered = tuple(tagged(all_by_id.get(rid, RuleResult(rid, "skipped", reason=critical_reason, applicability="skipped"))) for rid in MANDATORY)
    if not foundation_bad:
        measurements["room_usable_regions"] = {
            room_id: room_geometry.usable_measurements()
            for room_id, room_geometry in sorted(room_analysis.items())
            if room_geometry.usable_measurements()
        }
    findings = tuple(finding for item in ordered for finding in item.findings)
    validity = "invalid" if foundation_status == "fail" else ("undetermined" if foundation_status != "pass" else ("valid" if critical_status == "pass" else "invalid" if critical_status == "fail" else "undetermined"))
    acceptance = "rejected" if validity == "invalid" else "accepted" if validity == "valid" else "undetermined"
    if critical_status == "fail": acceptance = "rejected"
    if critical_status not in {"pass", "fail"} and foundation_status == "pass": acceptance = "undetermined"
    provenance = Provenance(EVALUATOR_VERSION, fingerprint(candidate), fingerprint(requirements), policy.fingerprint)
    return EvaluationResult(
        validity, ordered, findings, freeze(measurements), policy.fingerprint, provenance,
        quality_status, quality_score, quality_rules, domain_scores, domain_weights, coverage,
        "completed", 2, StageResult(foundation_status, foundation), critical_stage, functional_stage,
        critical_satisfaction, policy.data["evaluation"]["critical_score_ceiling"], quality_score,
        final_score, acceptance,
    )
