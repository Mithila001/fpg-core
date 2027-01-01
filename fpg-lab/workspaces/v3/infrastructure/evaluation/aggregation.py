"""Central quality-weight normalization; evaluators never own contributions."""

from __future__ import annotations

from .domain import RuleResult, freeze
from .rule_registry import QUALITY_IDS

RULE_DOMAIN = {
    **dict.fromkeys(("SH-01", "SH-02", "SH-03", "SH-04"), "room_shape"),
    **dict.fromkeys(("SI-01", "SI-02", "SI-03"), "room_sizing"),
    **dict.fromkeys(("FP-03", "FP-04", "FP-05"), "footprint"),
    **dict.fromkeys(("UT-02", "UT-03"), "utilization"),
    **dict.fromkeys(("EX-03", "PL-01", "PL-02", "PL-03"), "exposure_placement"),
    **dict.fromkeys(("OP-08", "OP-09", "OP-10", "OP-11", "OP-12"), "openings"),
    **dict.fromkeys(("CI-06", "CI-07", "CI-08"), "circulation"),
    **dict.fromkeys(("RE-01", "RE-02", "RE-03"), "relationships"),
}
assert set(RULE_DOMAIN) == set(QUALITY_IDS)


def aggregate_quality(rules: tuple[RuleResult, ...], policy, mandatory_validity: str) -> dict:
    """Normalize local and global weights, preserving missing-evidence denominator."""
    configured = policy.data["scoring"]
    global_weights = configured["weights"]
    settings = configured["rules"]
    by_id = {rule.rule_id: rule for rule in rules}
    effective = {}
    local = {}
    for domain in global_weights:
        candidates = [rule_id for rule_id, owner in RULE_DOMAIN.items()
                      if owner == domain and settings[rule_id]["enabled"]
                      and settings[rule_id]["weight"] > 0
                      and by_id.get(rule_id) is not None
                      and by_id[rule_id].applicability != "not_applicable"]
        denom = sum(settings[rule_id]["weight"] for rule_id in candidates)
        local[domain] = {rule_id: settings[rule_id]["weight"] / denom if denom else 0.0
                         for rule_id in candidates}
        for rule_id, fraction in local[domain].items():
            effective[rule_id] = fraction * global_weights[domain]

    active_domains = {RULE_DOMAIN[rule_id] for rule_id in effective}
    global_total = sum(global_weights[domain] for domain in active_domains)
    contributions = {}
    domain_scores = {}
    weighted_total = 0.0
    weighted_present = 0.0
    for domain in global_weights:
        ids = [rule_id for rule_id in effective if RULE_DOMAIN[rule_id] == domain]
        if not ids:
            domain_scores[domain] = None
            continue
        domain_weight_total = sum(settings[rule_id]["weight"] for rule_id in ids)
        score_total = 0.0
        score_weight = 0.0
        for rule_id in ids:
            rule = by_id[rule_id]
            score = rule.raw_score if rule.status == "measured" else None
            eweight = effective[rule_id] / global_total if global_total else 0.0
            contribution = score * eweight if score is not None else None
            contributions[rule_id] = {
                "enabled": settings[rule_id]["enabled"],
                "configured_weight": settings[rule_id]["weight"],
                "local_normalized_weight": local[domain][rule_id],
                "global_configured_weight": global_weights[domain],
                "effective_weight": eweight,
                "raw_score": score,
                "contribution": contribution,
                "status": rule.status,
                "applicability": rule.applicability,
            }
            if score is not None:
                score_total += score * settings[rule_id]["weight"]
                score_weight += settings[rule_id]["weight"]
                weighted_total += contribution
                weighted_present += eweight
        domain_scores[domain] = score_total / score_weight if score_weight == domain_weight_total else None

    for rule_id in QUALITY_IDS:
        if rule_id in contributions:
            continue
        rule = by_id.get(rule_id)
        conf = settings[rule_id]
        contributions[rule_id] = {
            "enabled": conf["enabled"],
            "configured_weight": conf["weight"],
            "local_normalized_weight": 0.0,
            "global_configured_weight": global_weights[RULE_DOMAIN[rule_id]],
            "effective_weight": 0.0,
            "raw_score": rule.raw_score if rule else None,
            "contribution": 0.0,
            "status": "missing" if rule is None else rule.status,
            "applicability": "unknown" if rule is None else rule.applicability,
        }

    coverage = weighted_present if global_total else 1.0
    scoring_enabled = global_total > 0
    complete = scoring_enabled and coverage >= 1.0 - 1e-12
    official = weighted_total if complete and mandatory_validity == "valid" else None
    if not scoring_enabled:
        status = "not_scored"
    elif mandatory_validity != "valid":
        status = "mandatory_invalid" if mandatory_validity == "invalid" else "blocked_by_validity"
    elif complete:
        status = "complete"
    else:
        status = "incomplete"
    return {
        "quality_status": status,
        "quality_score": official,
        "domain_scores": freeze(domain_scores),
        "domain_weights": freeze({domain: global_weights[domain] / global_total if global_total and domain in active_domains else 0.0 for domain in global_weights}),
        "coverage": freeze({"weighted": coverage, "measured_weight": weighted_present * global_total,
                            "enabled_weight": global_total, "scoring_enabled": scoring_enabled}),
        "contributions": freeze(contributions),
    }
