from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution

from .config import ScoringConfig
from .context import ScoringContextFactory
from .exceptions import EvaluatorExecutionError
from .registry import EvaluatorRegistry
from .manager import CandidateScoreManager
from .registry import EvaluatorRegistry
from .types import (
    CandidateScoringDetails,
    CandidateScoringInput,
    EvaluatorScoreSummary,
    ScoringResult,
)

__all__ = [
    "CandidateScoringDetails",
    "CandidateScoringInput",
    "EvaluatorExecutionError",
    "EvaluatorRegistry",
    "EvaluatorScoreSummary",
    "ScoringContextFactory",
    "ScoringConfig",
    "ScoringResult",
    "evaluate_candidate",
]


def evaluate_candidate(
    scoring_input: CandidateScoringInput,
    *,
    registry: EvaluatorRegistry,
    config: ScoringConfig,
    context_factory: ScoringContextFactory | None = None,
    include_details: bool = False,
) -> FeatureExecution[ScoringResult, CandidateScoringDetails]:
    """Public one-shot API for candidate scoring."""

    manager = CandidateScoreManager(
        registry=registry,
        config=config,
        context_factory=context_factory,
    )
    started_at = perf_counter()
    result, details = manager.score(scoring_input, include_details=include_details)
    return FeatureExecution(
        result=result,
        details=details,
        metadata=ExecutionMetadata(include_details, perf_counter() - started_at),
    )
