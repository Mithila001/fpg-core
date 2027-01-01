"""AI-facing submission, compact feedback, and bounded result snapshots."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, fields, is_dataclass
from enum import StrEnum
from threading import RLock
from types import MappingProxyType
from typing import Any, cast
from uuid import uuid4

from ..evaluation.aggregation import RULE_DOMAIN
from ..evaluation.contracts import ContractError, ResourceLimitError, parse_candidate_json
from ..evaluation.domain import EvaluationResult, Finding, RuleResult, fingerprint, thaw
from ..evaluation.engine import EVALUATOR_VERSION, evaluate
from .context import TaskContext
from .contracts import (
    CommunicationError, EvaluationDetailsData, EvaluationFeedbackData,
    OperationStatus, Response,
)

_MAX_SNAPSHOTS = 128
_MAX_DEFAULT_FINDINGS_PER_RULE = 8
_SNAPSHOTS: OrderedDict[str, "EvaluationSnapshot"] = OrderedDict()
_EXPIRED: set[str] = set()
_LOCK = RLock()


@dataclass(frozen=True, slots=True)
class EvaluationSnapshot:
    """One immutable evaluated result, bound to the context that produced it."""

    evaluation_id: str
    context_id: str
    result: EvaluationResult
    candidate: Any


def _value(value: Any) -> Any:
    if isinstance(value, MappingProxyType):
        return {key: _value(item) for key, item in value.items()}
    if isinstance(value, dict):
        return {key: _value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_value(item) for item in value]
    if isinstance(value, StrEnum):
        return value.value
    if is_dataclass(value):
        return {field.name: _value(getattr(value, field.name)) for field in fields(value)}
    return thaw(value)


def _finding_ref(rule_id: str, index: int, finding: Finding) -> str:
    subjects = ",".join(finding.subjects)
    return f"{rule_id}/{finding.code}/{subjects}/{index}"


def _finding_data(rule_id: str, index: int, finding: Finding) -> dict[str, Any]:
    return {
        "finding_ref": _finding_ref(rule_id, index, finding),
        "rule_id": finding.rule_id,
        "code": finding.code,
        "message": finding.message,
        "subjects": list(finding.subjects),
        "actual": _value(finding.actual),
        "expected": _value(finding.expected),
        "units": finding.units,
        "evidence": _value(finding.evidence),
    }


def _rule_data(rule: RuleResult, classification: str) -> dict[str, Any]:
    return {
        "rule_id": rule.rule_id,
        "stage": rule.stage,
        "category": rule.category,
        "rule_name": rule.rule_name,
        "classification": classification,
        "domain": None if classification == "mandatory" else RULE_DOMAIN.get(rule.rule_id),
        "status": rule.status,
        "applicability": rule.applicability,
        "reason": rule.reason,
        "raw_score": rule.raw_score,
        "measurements": _value(rule.measurements),
        "findings": [_finding_data(rule.rule_id, index, item) for index, item in enumerate(rule.findings)],
    }


def _finding_summary(rule_id: str, index: int, finding: Finding) -> dict[str, Any]:
    return {
        "finding_ref": _finding_ref(rule_id, index, finding),
        "rule_id": finding.rule_id,
        "code": finding.code,
        "subjects": list(finding.subjects),
        "actual": _value(finding.actual),
        "expected": _value(finding.expected),
        "units": finding.units,
        "message": finding.message,
    }


def _stage_summary(stage: Any) -> dict[str, Any] | None:
    if stage is None:
        return None
    return {
        "status": stage.status,
        "score": stage.score,
        "coverage": _value(stage.coverage),
        "reason": stage.reason,
    }


def _project(result: EvaluationResult, evaluation_id: str) -> EvaluationFeedbackData:
    failed = []
    blocked_counts: dict[tuple[str, str], int] = {}
    unresolved = [(rule, "error") for rule in result.quality_rules if rule.status == "error"]
    failed_rule_ids = {rule.rule_id for rule in result.rules if rule.status == "fail"}
    for rule in result.rules:
        if (rule.status == "pass" and isinstance(rule.measurements, (dict, MappingProxyType))
                and rule.measurements.get("analysis_complete") is False):
            unresolved.append((rule, "incomplete"))
        if rule.status != "fail" and rule.status not in {"blocked", "undetermined", "error", "skipped"}:
            continue
        if rule.status != "fail":
            key = (rule.stage, rule.status)
            blocked_counts[key] = blocked_counts.get(key, 0) + 1
            # Route results report the first blocked requirement's reason.
            # Keep the rule visible if other requirements are also incomplete.
            entrance_dependency = (
                rule.status == "blocked"
                and "OP-06" in failed_rule_ids
                and rule.reason == "main entrance designation is missing or ambiguous"
                and sum(not item["analysis_complete"]
                        for item in (rule.measurements or {}).get("requirements", ())) == 1
            )
            if rule.status != "skipped" and not entrance_dependency:
                unresolved.append((rule, rule.status))
            continue
        findings = [
            _finding_summary(rule.rule_id, i, item)
            for i, item in enumerate(rule.findings[:_MAX_DEFAULT_FINDINGS_PER_RULE])
        ]
        item = {"rule_id": rule.rule_id, "stage": rule.stage, "status": rule.status}
        item.update({"applicability": rule.applicability, "reason": rule.reason,
                     "findings": findings,
                     "findings_omitted": max(0, len(rule.findings) - len(findings))})
        failed.append(item)
    stage_order = {"foundational": 0, "critical": 1}
    failed.sort(key=lambda item: (stage_order.get(item["stage"], 2), item["rule_id"]))
    unresolved.sort(key=lambda item: (stage_order.get(item[0].stage, 2), item[0].rule_id))
    unresolved_rules = [
        {
            "rule_id": rule.rule_id, "stage": rule.stage, "status": status,
            "applicability": rule.applicability,
            "reason": rule.reason or ("Rule reported incomplete analysis." if status == "incomplete"
                                      else "Rule result is unresolved."),
            "details_reference": {
                "evaluation_id": evaluation_id, "capability": "get_evaluation_details", "rule_id": rule.rule_id,
            },
        }
        for rule, status in unresolved
    ]
    mandatory_unresolved = [item for item in unresolved_rules if item["stage"] != "functional"]
    quality_errors = [item for item in unresolved_rules if item["stage"] == "functional"]
    blocked = [
        {"stage": stage, "status": status, "count": count}
        for (stage, status), count in sorted(
            blocked_counts.items(),
            key=lambda item: (stage_order.get(item[0][0], 2), item[0][1]),
        )
    ]
    contributions = _value(result.measurements.get("quality_contributions", {}))
    domains = {rule_id: domain for rule_id, domain in RULE_DOMAIN.items()}
    deficiencies = []
    for rule in result.quality_rules:
        score = rule.raw_score
        contribution = contributions.get(rule.rule_id, {})
        weight = contribution.get("effective_weight")
        if rule.status != "measured" or score is None or weight is None or weight <= 0:
            continue
        loss = weight * (100 - score) / 100
        if loss >= 0.01:
            deficiencies.append({
                "rule_id": rule.rule_id,
                "domain": domains.get(rule.rule_id),
                "status": rule.status,
                "raw_score": score,
                "effective_weight": weight,
                "fractional_weighted_loss": loss,
                "quality_points_lost": loss * 100,
                "diagnostic_only": result.quality_score is None,
            })
    deficiencies.sort(key=lambda item: (
        -item["fractional_weighted_loss"],
        -(100 - item["raw_score"]), item["domain"] or "", item["rule_id"],
    ))
    significant_deficiencies = deficiencies[:8]
    domain_weights = _value(result.domain_weights or {})
    category_summary = {
        domain: {
            "score": score,
            "weight": domain_weights.get(domain, 0.0),
            "status": "measured" if score is not None else "unavailable",
        }
        for domain, score in sorted(_value(result.domain_scores or {}).items())
    }
    unavailable_counts: dict[str, int] = {}
    for rule in result.quality_rules:
        if rule.status in {"blocked", "undetermined", "error"}:
            unavailable_counts[rule.status] = unavailable_counts.get(rule.status, 0) + 1
    return cast(EvaluationFeedbackData, {
        "evaluation_id": evaluation_id,
        "input_status": "accepted",
        "execution_status": result.execution_status,
        "validity": result.validity,
        "acceptance_status": result.acceptance_status,
        "evaluation": {
            "foundational": _stage_summary(result.foundational),
            "critical": _stage_summary(result.critical),
            "functional": _stage_summary(result.functional),
            "critical_satisfaction": result.critical_satisfaction,
            "critical_score_ceiling": result.critical_score_ceiling,
            "raw_functional_score": result.raw_functional_score,
            "final_score": result.final_score,
            "final_score_availability": "available" if result.final_score is not None else "unavailable",
            "final_score_semantics": "combined_final_score",
        },
        "quality": {
            "status": result.quality_status,
            "score": result.quality_score,
            "score_semantics": "raw_functional_quality",
            "score_availability": "available" if result.quality_score is not None else "unavailable",
            "diagnostic_only": result.quality_score is None,
            "diagnostics_basis": "official_evaluation" if result.quality_score is not None else "diagnostic_only",
            "coverage": _value(result.coverage),
            "categories": category_summary,
            "unavailable_rule_counts": unavailable_counts,
        },
        "provenance": _value(result.provenance),
        "evaluator_version": result.provenance.evaluator_version,
        "mandatory": {"violations": failed, "blocked_or_undetermined": blocked,
                       "unresolved_rules": mandatory_unresolved},
        "quality_errors": quality_errors,
        "quality_deficiencies": significant_deficiencies,
        "quality_deficiencies_omitted": max(0, len(deficiencies) - len(significant_deficiencies)),
        "details_reference": {"evaluation_id": evaluation_id,
                              "capability": "get_evaluation_details"},
        "limitations": [
            "Quality deficiencies are ordered by fractional weighted loss, then raw score, domain and rule ID; quality_points_lost scales that fraction to the 0-100 score.",
            "A measured low quality rule identifies an improvement area; it does not establish a cause or prescribe a design change.",
            "For invalid or undetermined candidates, the official quality score may be unavailable.",
        ],
    })


def evaluate_candidate(context: TaskContext, candidate_document: str) -> Response[EvaluationFeedbackData]:
    """Parse and evaluate one complete candidate under this trusted context."""
    capability = "evaluate_candidate"
    if not isinstance(candidate_document, str):
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_candidate_document", "candidate_document must be a JSON string.", ("candidate_document",)))
    try:
        candidate = parse_candidate_json(candidate_document)
    except ResourceLimitError as exc:
        return Response(capability, context.id, OperationStatus.RESOURCE_LIMIT,
                        error=CommunicationError("candidate_limit", str(exc), ("candidate_document",)))
    except ContractError as exc:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_candidate", str(exc), ("candidate_document",)))
    try:
        result = evaluate(candidate, context.requirements, policy=context.policy)
    except ContractError as exc:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_candidate", str(exc), ("candidate_document",)))
    eval_id = "ev_" + fingerprint({
        "context_id": context.id,
        "candidate_fingerprint": result.provenance.candidate_fingerprint,
        "provenance": result.provenance,
    })[:32]
    snapshot = EvaluationSnapshot(eval_id, context.id, result, candidate)
    with _LOCK:
        existing = _SNAPSHOTS.get(eval_id)
        if existing is not None and existing.result != result:
            eval_id = f"{eval_id}_{uuid4().hex[:12]}"
            snapshot = EvaluationSnapshot(eval_id, context.id, result, candidate)
        elif existing is not None:
            snapshot = existing
        _SNAPSHOTS[eval_id] = snapshot
        _SNAPSHOTS.move_to_end(eval_id)
        _EXPIRED.discard(eval_id)
        while len(_SNAPSHOTS) > _MAX_SNAPSHOTS:
            expired_id, _ = _SNAPSHOTS.popitem(last=False)
            _EXPIRED.add(expired_id)
            if len(_EXPIRED) > _MAX_SNAPSHOTS * 4:
                _EXPIRED.pop()
    return Response(capability, context.id, OperationStatus.OK, _project(result, eval_id))


def detailed_evaluation_record(context: TaskContext, evaluation_id: str) -> dict[str, Any] | None:
    """Return the original immutable evaluator result for trusted local persistence."""
    with _LOCK:
        snapshot = _SNAPSHOTS.get(evaluation_id)
    if snapshot is None or snapshot.context_id != context.id:
        return None
    return {
        "evaluation_id": snapshot.evaluation_id,
        "context_id": snapshot.context_id,
        "candidate_fingerprint": snapshot.result.provenance.candidate_fingerprint,
        "result": _value(snapshot.result),
    }


def get_evaluation_details(
    context: TaskContext,
    evaluation_id: str,
    *,
    rule_ids: tuple[str, ...] = (),
    finding_refs: tuple[str, ...] = (),
    room_ids: tuple[str, ...] = (),
    opening_ids: tuple[str, ...] = (),
    domains: tuple[str, ...] = (),
    classification: str | None = None,
) -> Response[EvaluationDetailsData]:
    """Retrieve evidence from an existing snapshot without re-evaluation."""
    capability = "get_evaluation_details"
    selectors = (rule_ids, finding_refs, room_ids, opening_ids, domains)
    names = ("rule_ids", "finding_refs", "room_ids", "opening_ids", "domains")
    if not isinstance(evaluation_id, str) or not evaluation_id:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_evaluation_id", "evaluation_id must be a nonempty string.", ("evaluation_id",)))
    if classification not in (None, "mandatory", "quality"):
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_classification", "classification must be mandatory, quality, or omitted.", ("classification",)))
    normalized = []
    for name, values in zip(names, selectors):
        if (not isinstance(values, (tuple, list)) or len(values) > 256
                or any(not isinstance(value, str) or not value for value in values)):
            return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                            error=CommunicationError("invalid_input", f"{name} must be a list or tuple of at most 256 nonempty strings.", (name,)))
        normalized.append(set(values))
    rule_ids, finding_refs, room_ids, opening_ids, domains = normalized
    with _LOCK:
        snapshot = _SNAPSHOTS.get(evaluation_id)
        if snapshot is not None:
            _SNAPSHOTS.move_to_end(evaluation_id)
        expired = evaluation_id in _EXPIRED
    if snapshot is None:
        code = "evaluation_expired" if expired else "unknown_evaluation"
        message = "Evaluation snapshot expired from bounded retention." if expired else "No stored evaluation has this identifier."
        return Response(capability, context.id, OperationStatus.UNAVAILABLE,
                        limitations=(message,),
                        data={"evaluation_id": evaluation_id, "reference_status": code, "evidence_available": False})
    if snapshot.context_id != context.id:
        return Response(capability, context.id, OperationStatus.UNAVAILABLE,
                        data={"evaluation_id": evaluation_id, "reference_status": "context_mismatch", "evidence_available": False},
                        limitations=("The evaluation belongs to a different trusted context.",))
    all_rules = [_rule_data(rule, "mandatory") for rule in snapshot.result.rules]
    contributions = _value(snapshot.result.measurements.get("quality_contributions", {}))
    for rule in snapshot.result.quality_rules:
        item = _rule_data(rule, "quality")
        contribution = contributions.get(rule.rule_id, {})
        item["effective_weight"] = contribution.get("effective_weight")
        item["quality_contribution"] = contribution.get("contribution")
        all_rules.append(item)
    matched = []
    for rule in all_rules:
        if classification and rule["classification"] != classification:
            continue
        if rule_ids and rule["rule_id"] not in rule_ids:
            continue
        if domains and rule["domain"] not in domains:
            continue
        found = [item for item in rule["findings"] if
                 (not finding_refs or item["finding_ref"] in finding_refs) and
                 (not room_ids or any(subject in room_ids for subject in item["subjects"])) and
                 (not opening_ids or any(subject in opening_ids for subject in item["subjects"]))]
        if finding_refs and not found:
            continue
        measurements = rule["measurements"]
        if finding_refs:
            matched.append({**rule, "measurements": None, "findings": found})
        elif room_ids or opening_ids:
            wanted = set(room_ids) | set(opening_ids)
            selected_measurements = _filter_evidence(measurements, wanted)
            if selected_measurements is not None or found:
                matched.append({**rule, "measurements": selected_measurements, "findings": found})
        else:
            matched.append(rule)
    evidence_available = any(rule["measurements"] is not None or rule["findings"] or rule["reason"] for rule in matched)
    known_rule_ids = {item["rule_id"] for item in all_rules}
    known_finding_refs = {finding["finding_ref"] for item in all_rules for finding in item["findings"]}
    known_rooms = {room.id for room in snapshot.candidate.rooms}
    known_openings = {opening.id for opening in snapshot.candidate.openings}
    known_domains = set(RULE_DOMAIN.values())
    unknown = (sorted(rule_ids - known_rule_ids) + sorted(finding_refs - known_finding_refs)
               + sorted(room_ids - known_rooms) + sorted(opening_ids - known_openings)
               + sorted(domains - known_domains))
    selected_rule_results = [item for item in all_rules
                             if (not classification or item["classification"] == classification)
                             and (not rule_ids or item["rule_id"] in rule_ids)
                             and (not domains or item["domain"] in domains)]
    computationally_incomplete = any(item["status"] in {"blocked", "undetermined", "error"}
                                     for item in selected_rule_results)
    if unknown:
        reference_status = "unknown_selector"
    elif evidence_available:
        reference_status = "evidence_available"
    elif computationally_incomplete:
        reference_status = "unavailable_due_to_computational_limit"
    elif selected_rule_results:
        reference_status = "evidence_not_generated"
    else:
        reference_status = "no_matching_evidence"
    return Response(capability, context.id, OperationStatus.OK,
                    data={"evaluation_id": evaluation_id, "evidence_available": evidence_available,
                          "reference_status": reference_status, "unknown_selectors": unknown,
                          "rules": matched,
                          "provenance": _value(snapshot.result.provenance)},
                    limitations=() if evidence_available else (
                        "Evidence was unavailable because the selected evaluation rule was blocked, undetermined, or errored."
                        if computationally_incomplete else
                        "The valid selector matched no evidence generated during the original evaluation.",
                    ))


def _filter_evidence(value: Any, wanted: set[str]) -> Any:
    """Keep only subject-bearing records and containers that contain a match."""
    if isinstance(value, dict):
        direct = {key: item for key, item in value.items() if key in wanted}
        nested = {}
        for key, item in value.items():
            if key in direct:
                continue
            filtered = _filter_evidence(item, wanted)
            if filtered is not None:
                nested[key] = filtered
        if any(isinstance(value.get(key), str) and value[key] in wanted for key in
               ("room_id", "opening_id", "source_id", "destination_id", "source", "target",
                "garage_id", "best_related_room_id", "hallway_id")):
            return _value(value)
        if any(isinstance(value.get(key), (list, tuple, set))
               and any(isinstance(item, str) and item in wanted for item in value[key])
               for key in ("room_ids", "opening_ids", "subjects", "rooms", "pair", "traversed_rooms")):
            return _value(value)
        return {**direct, **nested} or None
    if isinstance(value, (list, tuple)):
        filtered = [item for item in (_filter_evidence(item, wanted) for item in value) if item is not None]
        return filtered or None
    return None
