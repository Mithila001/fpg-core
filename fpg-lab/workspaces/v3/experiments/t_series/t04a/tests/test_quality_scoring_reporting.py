from dataclasses import replace
from pathlib import Path

import pytest
from infrastructure.evaluation import evaluate, parse_candidate_json, parse_requirements_json
from infrastructure.evaluation.aggregation import QUALITY_IDS, RULE_DOMAIN, aggregate_quality
from infrastructure.evaluation.contracts import ContractError
from infrastructure.evaluation.domain import RuleResult, freeze, thaw
from infrastructure.evaluation.policy import load_policy_file, load_policy_toml
from infrastructure.evaluation.reporting import project
from infrastructure.evaluation.scoring import band, decreasing, increasing

ROOT = Path(__file__).resolve().parents[1]


def _inputs():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate = parse_candidate_json((ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8"))
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    return candidate, requirements, policy


def test_preference_functions_have_bounded_monotone_endpoints():
    assert increasing(0, 0, 10) == 0
    assert increasing(10, 0, 10) == 100
    assert increasing(5, 0, 10) < increasing(8, 0, 10)
    assert decreasing(10, 10, 20) == 100
    assert decreasing(20, 10, 20) == 0
    assert decreasing(18, 10, 20) < decreasing(12, 10, 20)
    assert band(2, 0, 3, 7, 10) < band(5, 0, 3, 7, 10)
    with pytest.raises(ValueError):
        increasing(float("nan"), 0, 1)


def test_quality_aggregation_uses_canonical_registry_categories():
    from infrastructure.evaluation.rule_registry import RULE_REGISTRY

    assert RULE_DOMAIN == {rule_id: RULE_REGISTRY[rule_id].category for rule_id in QUALITY_IDS}


def test_aggregation_normalizes_weights_and_keeps_blocked_evidence_in_denominator():
    _, _, policy = _inputs()
    rules = tuple(RuleResult(rule_id, "measured", raw_score=80, applicability="applicable") for rule_id in QUALITY_IDS)
    complete = aggregate_quality(rules, policy, "valid")
    assert complete["quality_score"] == pytest.approx(80)
    assert complete["coverage"]["weighted"] == pytest.approx(1)
    assert complete["coverage"]["measured_weight"] == pytest.approx(complete["coverage"]["enabled_weight"])
    blocked_rules = tuple(
        RuleResult(item.rule_id, "blocked", applicability="unknown") if item.rule_id == "FP-05" else item
        for item in rules
    )
    partial = aggregate_quality(blocked_rules, policy, "valid")
    assert partial["quality_score"] is None
    assert partial["quality_status"] == "incomplete"
    assert partial["coverage"]["weighted"] < 1
    assert partial["coverage"]["measured_weight"] == pytest.approx(
        partial["coverage"]["weighted"] * partial["coverage"]["enabled_weight"])
    invalid = aggregate_quality(rules, policy, "invalid")
    assert invalid["quality_score"] is None
    assert invalid["quality_status"] == "mandatory_invalid"


def test_missing_or_unknown_applicability_never_yields_a_complete_score():
    _, _, policy = _inputs()
    rules = tuple(RuleResult(rule_id, "measured", raw_score=80) for rule_id in QUALITY_IDS)
    for incomplete in (
        tuple(rule for rule in rules if rule.rule_id != "FP-05"),
        tuple(replace(rule, applicability="unknown") if rule.rule_id == "FP-05" else rule for rule in rules),
    ):
        result = aggregate_quality(incomplete, policy, "valid")
        assert result["quality_status"] == "incomplete"
        assert result["quality_score"] is None
        assert result["coverage"]["weighted"] < 1


def test_compact_and_detailed_projection_share_semantics_and_keep_detail_separate():
    candidate, requirements, policy = _inputs()
    result = evaluate(candidate, requirements, policy=policy)
    compact, detailed = project(result, "compact"), project(result, "detailed")
    assert compact["validity"] == detailed["validity"] == result.validity
    assert compact["quality"] == {key: detailed["quality"][key] for key in ("status", "score", "coverage", "domains", "domain_weights")}
    assert compact["provenance"] == detailed["provenance"]
    assert detailed["schema_version"] == 2
    assert detailed["quality"]["score"] == result.raw_functional_score == result.quality_score
    assert detailed["evaluation"]["final_score"] == result.final_score
    assert compact["evaluation"]["final_score_availability"] == detailed["evaluation"]["final_score_availability"]
    assert compact["evaluator_version"] == detailed["evaluator_version"] == result.provenance.evaluator_version
    assert detailed["mandatory"]["rules"][0]["stage"] == "foundational"
    assert detailed["mandatory"]["rules"][0]["category"] == "CT"
    assert "rules" not in compact["quality"]
    assert len(detailed["quality"]["rules"]) == len(QUALITY_IDS)
    assert len(detailed["mandatory"]["rules"]) == 32
    assert "quality_contributions" not in compact["measurements"]
    assert "FP-03" in detailed["quality"]["weights"]


def test_zero_quality_weights_preserve_mandatory_validity_and_disable_score():
    candidate, requirements, policy = _inputs()
    mandatory_result = evaluate(candidate, requirements, policy=policy)
    data = dict(policy.data)
    scoring = dict(data["scoring"])
    scoring["weights"] = {key: 0 for key in scoring["weights"]}
    data["scoring"] = scoring
    zero_policy = replace(policy, data=freeze(data))
    result = evaluate(candidate, requirements, policy=zero_policy)
    assert result.quality_status == "not_scored"
    assert result.quality_score is None
    assert result.validity == mandatory_result.validity


def test_policy_weight_variant_changes_effective_contributions_without_rule_changes():
    _, _, policy = _inputs()
    rules = tuple(RuleResult(rule_id, "measured", raw_score=100 if rule_id.startswith("SH-") else 0,
                             applicability="applicable") for rule_id in QUALITY_IDS)
    baseline = aggregate_quality(rules, policy, "valid")
    data = thaw(policy.data)
    data["scoring"]["weights"]["DM"] = 34
    variant = replace(policy, data=freeze(data))
    adjusted = aggregate_quality(rules, variant, "valid")
    assert adjusted["quality_score"] > baseline["quality_score"]
    assert adjusted["contributions"]["SH-01"]["global_configured_weight"] == 34
    assert adjusted["contributions"]["SH-01"]["raw_score"] == 100


def test_policy_rejects_invalid_quality_penalty_and_spread_thresholds():
    text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    with pytest.raises(ContractError, match="full_penalty_ratio_delta must be positive"):
        load_policy_toml(text.replace("full_penalty_ratio_delta = 0.5", "full_penalty_ratio_delta = 0", 1))
    with pytest.raises(ContractError, match="zero_spread > preferred_spread"):
        load_policy_toml(text.replace("preferred_spread = 0.5\nzero_spread = 1", "preferred_spread = 0.5\nzero_spread = 0.5", 1))

