"""Fast independent V3 workspace check used by the Lab-wide verifier."""

from pathlib import Path

from .contracts import parse_requirements_toml
from .domain import Candidate
from .engine import MANDATORY, OWNER, RULE_REGISTRY, evaluate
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
    assert len(OWNER) == len(MANDATORY)
    assert tuple(RULE_REGISTRY) == MANDATORY
    print("V3 independent evaluation contracts, policy, presets, and mandatory registry: OK")
