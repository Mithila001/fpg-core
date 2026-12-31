"""Trusted, immutable design task context shared by AI communication calls."""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..evaluation.domain import Policy, Requirements, fingerprint
from ..evaluation.engine import EVALUATOR_VERSION
from ..evaluation.policy import validate_requirements
from .contracts import SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class TaskContext:
    """Host-established task snapshot; capabilities cannot replace its policy."""

    id: str
    requirements: Requirements
    policy: Policy
    evaluator_version: str = EVALUATOR_VERSION
    schema_version: int = SCHEMA_VERSION


def create_task_context(requirements: Requirements, policy: Policy) -> TaskContext:
    """Validate trusted inputs and identify their exact resolved snapshot."""
    validate_requirements(requirements, policy)
    requirements = replace(
        requirements,
        rooms=tuple(sorted(requirements.rooms, key=lambda room: room.id)),
        required_openings=tuple(sorted(requirements.required_openings)),
    )
    context_id = fingerprint({
        "schema_version": SCHEMA_VERSION,
        "evaluator_version": EVALUATOR_VERSION,
        "requirements": requirements,
        "policy_fingerprint": policy.fingerprint,
    })
    return TaskContext(context_id, requirements, policy)
