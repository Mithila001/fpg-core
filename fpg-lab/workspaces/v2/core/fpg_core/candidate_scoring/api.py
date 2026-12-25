from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution

from .config import ScoringConfig
from .context import ScoringContextFactory
from .exceptions import EvaluatorExecutionError
from .registry import EvaluatorRegistry
from .manager import CandidateScoreManager
from .types import (
    CandidateScoringDetails,
    CandidateScoringRequest,
    EvaluatorScoreSummary,
    ScoringResult,
)
from .validation import validate_scoring_config as _validate_scoring_config

__all__ = [
    "CandidateScoringDetails",
    "CandidateScoringRequest",
    "EvaluatorExecutionError",
    "EvaluatorRegistry",
    "EvaluatorScoreSummary",
    "ScoringContextFactory",
    "ScoringConfig",
    "ScoringResult",
    "evaluate_candidate",
    "validate_scoring_config",
]


def validate_scoring_config(
    config: ScoringConfig, registry: EvaluatorRegistry | None = None
) -> None:
    """Validate candidate scoring rules against the selected evaluator registry."""
    _validate_scoring_config(config, registry or create_default_registry())


def evaluate_candidate(
    scoring_input: CandidateScoringRequest,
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
