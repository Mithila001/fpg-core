"""Mandatory common evaluation."""

from ..domain import Finding, RuleResult, freeze


def _finding(rule_id, code, message, subjects=(), actual=None, expected=None, units=None, evidence=None):
    return Finding(rule_id, code, message, tuple(subjects), freeze(actual), freeze(expected), units, freeze(evidence))


def _rr(rule_id, failures=(), *, status=None, measurements=None, reason=None):
    failures = tuple(failures)
    if status == "not_applicable" and failures:
        status = "fail"
    resolved = status or ("fail" if failures else "pass")
    applicability = {"not_applicable": "not_applicable", "disabled": "disabled", "skipped": "skipped"}.get(resolved, "applicable")
    return RuleResult(rule_id, resolved, failures, freeze(measurements), reason, applicability)
