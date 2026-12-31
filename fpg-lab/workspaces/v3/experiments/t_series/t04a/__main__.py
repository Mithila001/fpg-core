"""Evaluate externally supplied floor-plan JSON against trusted V3 inputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from infrastructure.evaluation import (
    evaluate,
    load_policy_file,
    parse_candidate_json,
    parse_requirements_json,
    parse_requirements_toml,
    validate_requirements,
)
from infrastructure.evaluation.contracts import ContractError, ResourceLimitError
from infrastructure.evaluation.domain import ExecutionOptions
from infrastructure.evaluation.reporting import project

ROOT = Path(__file__).resolve().parent


def _error(kind: str, exc: Exception) -> int:
    print(json.dumps({
        "schema_version": 1,
        "input_status": "accepted" if kind == "evaluation_error" else "rejected",
        "execution_status": "failed" if kind == "evaluation_error" else "not_started",
        "validity": "execution_error" if kind == "evaluation_error" else "input_error",
        "quality": {"status": "not_available", "score": None, "coverage": None, "domains": {}},
        "error": {"kind": kind, "message": str(exc)},
    }, ensure_ascii=False))
    return {"candidate_input": 2, "trusted_requirements": 3, "trusted_policy": 4, "resource_limit": 5, "evaluation_error": 6}[kind]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="candidate floor-plan JSON")
    parser.add_argument("--requirements", type=Path, default=ROOT / "requirements.default.toml", help="trusted requirements JSON or TOML")
    parser.add_argument("--policy", type=Path, default=ROOT / "configuration.default.toml", help="trusted V3 policy TOML")
    parser.add_argument("--compact", action="store_true", help="omit per-rule measurements and finding evidence")
    args = parser.parse_args(argv)
    try:
        candidate = parse_candidate_json(args.candidate.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ContractError) as exc:
        return _error("resource_limit" if isinstance(exc, ResourceLimitError) else "candidate_input", exc)
    try:
        text = args.requirements.read_text(encoding="utf-8")
        requirements = parse_requirements_json(text) if args.requirements.suffix.lower() == ".json" else parse_requirements_toml(text)
    except (OSError, UnicodeError, ContractError) as exc:
        return _error("resource_limit" if isinstance(exc, ResourceLimitError) else "trusted_requirements", exc)
    try:
        policy = load_policy_file(args.policy)
    except ContractError as exc:
        return _error("resource_limit" if isinstance(exc, ResourceLimitError) else "trusted_policy", exc)
    try:
        validate_requirements(requirements, policy)
    except ContractError as exc:
        return _error("trusted_requirements", exc)
    try:
        result = evaluate(candidate, requirements, policy=policy,
                          options=ExecutionOptions("compact" if args.compact else "detailed"))
    except Exception as exc:
        return _error("evaluation_error", exc)
    document = project(result, "compact" if args.compact else "detailed")
    print(json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False))
    return 0 if result.validity == "valid" else 1


if __name__ == "__main__":
    raise SystemExit(main())
