"""Fast independent V3 workspace check used by the Lab-wide verifier."""

from pathlib import Path

from .contracts import parse_requirements_toml
from .domain import Candidate
from .engine import CRITICAL_IDS, FOUNDATIONAL_IDS, MANDATORY, OWNER, RULE_REGISTRY, evaluate
from .rule_registry import APPLICABILITY_SCOPES, CATEGORIES
from .policy import load_policy_file, validate_requirements


def verify() -> None:
    root = Path(__file__).resolve().parents[2]
    experiment = root / "experiments" / "t_series" / "t04a"
    policy = load_policy_file(experiment / "configuration.default.toml")
    for name in ("requirements.default.toml", "requirements.average.toml"):
        requirements = parse_requirements_toml((experiment / name).read_text(encoding="utf-8"))
        validate_requirements(requirements, policy)
        result = evaluate(Candidate((), ()), requirements, policy=policy)
        assert result.validity == "invalid"
        assert tuple(rule.rule_id for rule in result.rules) == MANDATORY
        assert result.foundational.status == "fail"
        assert result.critical.status == result.functional.status == "skipped"
        assert result.final_score is None
    assert len(OWNER) == len(MANDATORY)
    assert {key for key, rule in RULE_REGISTRY.items() if rule.mandatory} == set(MANDATORY)
    assert {rule_id for rule_id, rule in RULE_REGISTRY.items() if rule.stage == "critical"} == set(CRITICAL_IDS)
    assert {rule_id for rule_id, rule in RULE_REGISTRY.items() if rule.stage == "foundational"} == set(FOUNDATIONAL_IDS)
    assert len(RULE_REGISTRY) == len(set(RULE_REGISTRY))
    assert all(rule.name and rule.category in CATEGORIES and rule.applicability in APPLICABILITY_SCOPES and rule.evaluator_id
               and rule.configuration_parameters is not None and rule.prerequisites is not None
               for rule in RULE_REGISTRY.values())
    print("V3 staged evaluation, trusted policy, and canonical rule registry: OK")
