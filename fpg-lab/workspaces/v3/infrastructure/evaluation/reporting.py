"""Compact and detailed projections of one immutable evaluation result."""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from enum import StrEnum
from types import MappingProxyType

from .domain import thaw


def _value(value):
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


def project(result, detail: str = "compact") -> dict:
    if detail not in {"compact", "detailed"}:
        raise ValueError("detail must be 'compact' or 'detailed'")
    mandatory = [_value(rule) for rule in result.rules]
    quality = [_value(rule) for rule in result.quality_rules]
    measurements = _value(result.measurements)
    if detail == "compact":
        measurements.pop("quality_contributions", None)
        measurements.pop("quality_rule_measurements", None)
    doc = {
        "schema_version": result.schema_version,
        "input_status": "accepted",
        "execution_status": result.execution_status,
        "validity": result.validity,
        "acceptance_status": result.acceptance_status,
        "evaluation": {
            "foundational": _value(result.foundational),
            "critical": _value(result.critical),
            "functional": _value(result.functional),
            "critical_satisfaction": result.critical_satisfaction,
            "critical_score_ceiling": result.critical_score_ceiling,
            "raw_functional_score": result.raw_functional_score,
            "final_score": result.final_score,
            "final_score_availability": "available" if result.final_score is not None else "unavailable",
        },
        "quality": {
            "status": result.quality_status,
            "score": result.quality_score,
            "coverage": _value(result.coverage),
            "domains": _value(result.domain_scores),
            "domain_weights": _value(result.domain_weights),
        },
        "policy_fingerprint": result.policy_fingerprint,
        "provenance": _value(result.provenance),
        "evaluator_version": result.provenance.evaluator_version,
        "mandatory": {
            "violations": [item for item in mandatory if item["status"] == "fail"],
            "blocked": [item for item in mandatory if item["status"] in {"blocked", "undetermined", "error"}],
        },
        "quality_issues": [item for item in quality if item.get("findings") or item.get("status") in {"blocked", "error"}],
        "measurements": measurements,
    }
    if detail == "detailed":
        doc["mandatory"]["rules"] = mandatory
        doc["quality"]["rules"] = quality
        doc["quality"]["weights"] = _value(result.measurements.get("quality_contributions", {}))
        doc["findings"] = [_value(item) for item in (*result.findings,
                                                      *(finding for rule in result.quality_rules for finding in rule.findings))]
    else:
        doc["mandatory"] = {
            "violations": [_value(item) for item in result.findings if item.rule_id in {rule.rule_id for rule in result.rules if rule.status == "fail"}],
            "blocked": [{"rule_id": rule.rule_id, "reason": rule.reason} for rule in result.rules if rule.status in {"blocked", "undetermined", "error"}],
        }
        doc["quality_issues"] = [
            {"rule_id": rule.rule_id, "status": rule.status, "score": rule.raw_score,
             "reason": rule.reason, "findings": [_value(finding) for finding in rule.findings]}
            for rule in result.quality_rules if rule.findings or rule.status in {"blocked", "error"}
        ]
    return doc
