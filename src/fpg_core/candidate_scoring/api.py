from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from .config import ScoringConfig
from .context import ScoringContextFactory
from .defaults import create_default_registry, decode_scoring_config
from .exceptions import (
    EvaluatorExecutionError,
    ScoringConfigurationError,
    ScoringInputError,
)
from .manager import CandidateScoreManager
from .registry import EvaluatorRegistry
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
    "decode_scoring_config",
    "validate_scoring_config",
]


def validate_scoring_config(
    config: ScoringConfig, registry: EvaluatorRegistry | None = None
) -> None:
    """Validate candidate scoring rules against the selected evaluator registry."""
    if not isinstance(config, ScoringConfig):
        raise ScoringConfigurationError("config must be a ScoringConfig instance")
    if registry is not None and not isinstance(registry, EvaluatorRegistry):
        raise ScoringConfigurationError("registry must be an EvaluatorRegistry instance or None")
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

    if not isinstance(scoring_input, CandidateScoringRequest):
        raise ScoringInputError("scoring_input must be a CandidateScoringRequest instance")
    if not isinstance(registry, EvaluatorRegistry):
        raise ScoringConfigurationError("registry must be an EvaluatorRegistry instance")
    if not isinstance(config, ScoringConfig):
        raise ScoringConfigurationError("config must be a ScoringConfig instance")
    if context_factory is not None and not isinstance(context_factory, ScoringContextFactory):
        raise ScoringConfigurationError("context_factory must be a ScoringContextFactory instance or None")
    if not isinstance(include_details, bool):
        raise ScoringInputError("include_details must be a boolean")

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
