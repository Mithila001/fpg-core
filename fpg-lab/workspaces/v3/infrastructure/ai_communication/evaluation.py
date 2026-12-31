"""AI-facing submission, compact feedback, and bounded result snapshots."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, fields, is_dataclass
from enum import StrEnum
from threading import RLock
from types import MappingProxyType
from typing import Any

from ..evaluation.aggregation import RULE_DOMAIN
from ..evaluation.contracts import ContractError, ResourceLimitError, parse_candidate_json
from ..evaluation.domain import EvaluationResult, Finding, RuleResult, fingerprint, thaw
from ..evaluation.engine import EVALUATOR_VERSION, evaluate
from .context import TaskContext
from .contracts import CommunicationError, OperationStatus, Response

_MAX_SNAPSHOTS = 128
_SNAPSHOTS: OrderedDict[str, "EvaluationSnapshot"] = OrderedDict()
_EXPIRED: set[str] = set()
_LOCK = RLock()


@dataclass(frozen=True, slots=True)
class EvaluationSnapshot:
    """One immutable evaluated result, bound to the context that produced it."""

    evaluation_id: str
    context_id: str
    result: EvaluationResult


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
        "classification": classification,
        "domain": None if classification == "mandatory" else RULE_DOMAIN.get(rule.rule_id),
        "status": rule.status,
        "applicability": rule.applicability,
        "reason": rule.reason,
        "raw_score": rule.raw_score,
        "measurements": _value(rule.measurements),
        "findings": [_finding_data(rule.rule_id, index, item) for index, item in enumerate(rule.findings)],
    }


def _project(result: EvaluationResult, evaluation_id: str) -> dict[str, Any]:
    mandatory = [_rule_data(rule, "mandatory") for rule in result.rules]
    failed = [rule for rule in mandatory if rule["status"] == "fail"]
    blocked = [rule for rule in mandatory if rule["status"] in {"blocked", "undetermined", "error"}]
    quality = [_rule_data(rule, "quality") for rule in result.quality_rules]
    contributions = _value(result.measurements.get("quality_contributions", {}))
    domains = {rule_id: domain for rule_id, domain in RULE_DOMAIN.items()}
    deficiencies = []
    for item in quality:
        score = item["raw_score"]
        contribution = contributions.get(item["rule_id"], {})
        weight = contribution.get("effective_weight")
        if item["status"] != "measured" or score is None:
            continue
        loss = None if weight is None else weight * (100 - score) / 100
        if score < 70 or (loss is not None and loss >= 0.01):
            deficiencies.append({
                "rule_id": item["rule_id"],
                "domain": domains.get(item["rule_id"]),
                "status": item["status"],
                "raw_score": score,
                "effective_weight": weight,
                "weighted_quality_loss": loss,
                "diagnostic_only": result.quality_score is None,
                "measurements": item["measurements"],
                "findings": item["findings"],
            })
    deficiencies.sort(key=lambda item: (
        -(item["weighted_quality_loss"] if item["weighted_quality_loss"] is not None else -1),
        -(100 - item["raw_score"]), item["domain"] or "", item["rule_id"],
    ))
    return {
        "evaluation_id": evaluation_id,
        "input_status": "accepted",
        "execution_status": result.execution_status,
        "validity": result.validity,
        "quality": {
            "status": result.quality_status,
            "score": result.quality_score,
            "score_availability": "available" if result.quality_score is not None else "unavailable",
            "diagnostic_only": result.quality_score is None,
            "diagnostics_basis": "official_evaluation" if result.quality_score is not None else "diagnostic_only",
            "coverage": _value(result.coverage),
            "unavailable_rules": [
                {"rule_id": rule.rule_id, "status": rule.status, "reason": rule.reason}
                for rule in result.quality_rules if rule.status in {"blocked", "undetermined", "error"}
            ],
        },
        "provenance": _value(result.provenance),
        "mandatory": {"violations": failed, "blocked_or_undetermined": blocked},
        "quality_deficiencies": deficiencies,
        "limitations": [
            "Quality deficiencies are ordered by weighted quality loss, then raw score, domain and rule ID.",
            "A measured low quality rule identifies an improvement area; it does not establish a cause or prescribe a design change.",
            "For invalid or undetermined candidates, the official quality score may be unavailable.",
        ],
    }


def evaluate_candidate(context: TaskContext, candidate_document: str) -> Response[dict[str, Any]]:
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
    snapshot = EvaluationSnapshot(eval_id, context.id, result)
    with _LOCK:
        _SNAPSHOTS[eval_id] = snapshot
        _SNAPSHOTS.move_to_end(eval_id)
        _EXPIRED.discard(eval_id)
        while len(_SNAPSHOTS) > _MAX_SNAPSHOTS:
            expired_id, _ = _SNAPSHOTS.popitem(last=False)
            _EXPIRED.add(expired_id)
            if len(_EXPIRED) > _MAX_SNAPSHOTS * 4:
                _EXPIRED.pop()
    return Response(capability, context.id, OperationStatus.OK, _project(result, eval_id))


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
) -> Response[dict[str, Any]]:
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
    for name, values in zip(names, selectors):
        if not isinstance(values, tuple) or len(values) > 256 or any(not isinstance(value, str) or not value for value in values):
            return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                            error=CommunicationError("invalid_selector", f"{name} must be a tuple of at most 256 nonempty strings.", (name,)))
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
        measurements = rule["measurements"]
        if room_ids or opening_ids:
            wanted = set(room_ids) | set(opening_ids)
            if isinstance(measurements, dict):
                selected_measurements = {key: value for key, value in measurements.items() if key in wanted}
            else:
                selected_measurements = {}
            if selected_measurements or found:
                matched.append({**rule, "measurements": selected_measurements or None, "findings": found})
        elif finding_refs:
            if found:
                matched.append({**rule, "findings": found})
        else:
            matched.append(rule)
    evidence_available = any(rule["measurements"] is not None or rule["findings"] or rule["reason"] for rule in matched)
    return Response(capability, context.id, OperationStatus.OK,
                    data={"evaluation_id": evaluation_id, "evidence_available": evidence_available, "rules": matched,
                          "provenance": _value(snapshot.result.provenance)},
                    limitations=() if evidence_available else ("No matching evidence was generated during the original evaluation.",))
