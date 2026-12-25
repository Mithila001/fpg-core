from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypeAlias

from ..domain import FeatureExecution, FloorPlan, FloorPlanGenerationSpec
from .types import (
    EvaluatorExecutionResult,
    EvaluatorKey,
    FloorPlanScoringResult,
    ScoreFinding,
    ScoringGroupResult,
)


@dataclass(frozen=True, slots=True)
class FloorPlanScoringRequest:
    """Floor plan and generation specification to score."""

    floor_plan: FloorPlan
    specification: FloorPlanGenerationSpec

    def __post_init__(self) -> None:
        if not isinstance(self.floor_plan, FloorPlan):
            raise TypeError("floor_plan must be a FloorPlan instance.")
        if not isinstance(self.specification, FloorPlanGenerationSpec):
            raise TypeError("specification must be a FloorPlanGenerationSpec instance.")


@dataclass(frozen=True, slots=True)
class FloorPlanScoringDetails:
    """Optional evaluator findings, metrics, and visualization payloads."""

    evaluator_results: tuple[EvaluatorExecutionResult, ...]
    findings: tuple[ScoreFinding, ...] = ()


@dataclass(frozen=True, slots=True)
class EvaluatorDiagnostic:
    """Independent diagnostic attempt with no allocation in the official score."""

    evaluator_key: EvaluatorKey
    status: Literal["completed", "not_applicable", "unavailable", "failed"]
    evaluation: EvaluatorExecutionResult | None = None
    error: str | None = None


FloorPlanScoringExecution: TypeAlias = FeatureExecution[
    FloorPlanScoringResult,
    FloorPlanScoringDetails,
]


__all__ = [
    "EvaluatorDiagnostic",
    "FloorPlanScoringDetails",
    "FloorPlanScoringExecution",
    "FloorPlanScoringRequest",
]
