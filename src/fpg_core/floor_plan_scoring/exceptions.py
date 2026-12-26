from ..exceptions import (
    CoreError,
    ExecutionError,
    InvalidConfigurationError,
    InvalidInputError,
)


class FloorPlanScoringError(CoreError):
    """Base exception for the floor-plan scoring package."""


class ScoringInputError(FloorPlanScoringError, InvalidInputError):
    """Raised when floor-plan or specification data is structurally broken."""


class ScoringConfigurationError(FloorPlanScoringError, InvalidConfigurationError):
    """Raised when a scoring profile or registry is inconsistent."""


class EvaluatorRegistrationError(FloorPlanScoringError, InvalidConfigurationError):
    """Raised for duplicate or missing evaluator registrations."""


class EvaluatorContractError(FloorPlanScoringError, ExecutionError):
    """Raised when an evaluator returns a result outside the common contract."""


class EvaluatorExecutionError(FloorPlanScoringError, ExecutionError):
    """Raised when an evaluator fails unexpectedly while scoring."""
