from ..exceptions import (
    CoreError,
    ExecutionError,
    InvalidConfigurationError,
    InvalidInputError,
)


class CandidateScoringError(CoreError):
    """Base exception for the candidate scoring framework."""


class ScoringConfigurationError(CandidateScoringError, InvalidConfigurationError):
    """Raised when manager or evaluator configuration is invalid."""


class ScoringInputError(CandidateScoringError, InvalidInputError):
    """Raised when the candidate scoring input is structurally invalid."""


class EvaluatorContractError(CandidateScoringError, ExecutionError):
    """Raised when an evaluator violates the standard evaluator contract."""


class EvaluatorExecutionError(CandidateScoringError, ExecutionError):
    """Raised when an evaluator fails to execute successfully."""


class EvaluatorRegistrationError(CandidateScoringError, InvalidConfigurationError):
    """Raised for duplicate or missing evaluator registrations."""
