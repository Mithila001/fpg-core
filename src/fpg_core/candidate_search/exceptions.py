"""Candidate-search exceptions exposed at the feature boundary."""


from ..exceptions import (
    CoreError,
    ExecutionError,
    InvalidConfigurationError,
    InvalidInputError,
)


class CandidateSearchError(CoreError):
    """Base exception for candidate-search execution failures."""


class CandidateSearchStateError(CandidateSearchError, ExecutionError, RuntimeError):
    """Raised when session methods are called in an invalid order or state."""


class CandidateSearchInputError(CandidateSearchError, InvalidInputError, ValueError):
    """Raised when prepared candidate-search request data is invalid."""


class CandidateSearchConfigurationError(CandidateSearchError, InvalidConfigurationError):
    """Raised when candidate-search policy is invalid."""
