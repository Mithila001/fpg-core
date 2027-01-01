from dataclasses import replace
from pathlib import Path

import pytest

from infrastructure.evaluation import load_policy_file, load_policy_toml, parse_candidate_json, parse_requirements_json
from infrastructure.evaluation import engine
from infrastructure.evaluation.evaluators import shape_sizing


ROOT = Path(__file__).resolve().parents[1]


def inputs():
    return (parse_candidate_json((ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")),
            parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")),
            load_policy_file(ROOT / "configuration.default.toml"))


@pytest.mark.parametrize("status", ["undetermined", "blocked", "error"])
def test_foundation_uncertainty_never_runs_architectural_analysis(monkeypatch, status):
    candidate, requirements, policy = inputs()
    original = engine._evaluate_inventory

    def uncertain(*args):
        results = original(*args)
        return [replace(results[0], status=status, reason="injected uncertainty"), *results[1:]]

    monkeypatch.setattr(engine, "_evaluate_inventory", uncertain)
    monkeypatch.setattr(engine, "analyze_rooms", lambda *args: pytest.fail("architectural analysis ran"))
    result = engine.evaluate(candidate, requirements, policy=policy)
    assert result.foundational.status == "blocked"
    assert result.critical.status == result.functional.status == "skipped"
    assert result.final_score is None


@pytest.mark.parametrize("status", ["undetermined", "blocked", "error"])
def test_critical_uncertainty_never_runs_functional_analysis(monkeypatch, status):
    candidate, requirements, policy = inputs()
    original = engine._mandatory_room_sizes

    def uncertain(*args):
        results = original(*args)
        return [replace(results[0], status=status, reason="injected uncertainty"), *results[1:]]

    monkeypatch.setattr(engine, "_mandatory_room_sizes", uncertain)
    monkeypatch.setattr(shape_sizing, "evaluate", lambda *args, **kwargs: pytest.fail("functional analysis ran"))
    result = engine.evaluate(candidate, requirements, policy=policy)
    assert result.foundational.status == "pass"
    assert result.critical.status == "blocked"
    assert result.functional.status == "skipped"
    assert result.final_score is None


def test_critical_success_runs_functional_analysis_and_incomplete_result_has_no_score(monkeypatch):
    candidate, requirements, policy = inputs()
    original = shape_sizing.evaluate
    calls = []

    def incomplete(*args, **kwargs):
        calls.append(True)
        results = original(*args, **kwargs)
        return (replace(results[0], status="blocked", raw_score=None, reason="injected uncertainty"), *results[1:])

    monkeypatch.setattr(shape_sizing, "evaluate", incomplete)
    result = engine.evaluate(candidate, requirements, policy=policy)
    assert calls and result.critical.status == "pass"
    assert result.functional.status == "blocked"
    assert result.raw_functional_score is result.final_score is None


def test_refined_evaluator_has_distinct_version_provenance():
    candidate, requirements, policy = inputs()
    assert engine.evaluate(candidate, requirements, policy=policy).provenance.evaluator_version == "3.1"


def test_acceptable_plans_distinguish_functional_quality_and_identify_weak_opening():
    candidate, requirements, policy = inputs()
    text = (ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    weaker = parse_candidate_json(text.replace("[[40, 14], [40, 24]]", "[[40, 2], [40, 12]]"))
    strong = engine.evaluate(candidate, requirements, policy=policy)
    weak = engine.evaluate(weaker, requirements, policy=policy)
    assert strong.foundational.status == strong.critical.status == "pass"
    assert weak.foundational.status == weak.critical.status == "pass"
    assert strong.functional.status == weak.functional.status == "measured"
    assert 70 < weak.raw_functional_score < strong.raw_functional_score < 100
    assert weak.final_score == pytest.approx(50 + weak.raw_functional_score / 2)
    rule = next(rule for rule in weak.quality_rules if rule.rule_id == "OP-09")
    assert any(finding.subjects == ("living_kitchen",) and finding.code == "OPENING_CLEARANCE_BELOW_PREFERENCE"
               for finding in rule.findings)
    contributions = weak.measurements["quality_contributions"]
    assert sum(item["contribution"] or 0 for item in contributions.values()) == pytest.approx(weak.raw_functional_score)


def test_weighted_critical_failure_maps_eighty_percent_to_forty():
    candidate, _, _ = inputs()
    text = (ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")
    requirements = parse_requirements_json(text.replace('"width": 200, "length": 150', '"width": 90, "length": 70'))
    config = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    policy = load_policy_toml(config.replace('"GE-02" = 1', '"GE-02" = 3.5'))
    result = engine.evaluate(candidate, requirements, policy=policy)
    assert result.critical.status == "fail"
    assert result.critical_satisfaction == pytest.approx(0.8)
    assert result.final_score == pytest.approx(40)
    assert result.functional.status == "skipped"


@pytest.mark.parametrize(("quality", "ceiling", "expected"), [(80, 50, 90), (100, 50, 100), (0, 40, 40), (80, 40, 88)])
def test_combined_score_mapping_for_complete_quality(monkeypatch, quality, ceiling, expected):
    candidate, requirements, _ = inputs()
    config = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    policy = load_policy_toml(config.replace("critical_score_ceiling = 50", f"critical_score_ceiling = {ceiling}"))
    original = engine.aggregate_quality

    def measured(*args):
        return {**original(*args), "quality_score": quality, "quality_status": "complete"}

    monkeypatch.setattr(engine, "aggregate_quality", measured)
    result = engine.evaluate(candidate, requirements, policy=policy)
    assert result.critical.status == "pass"
    assert result.raw_functional_score == quality
    assert result.final_score == pytest.approx(expected)
