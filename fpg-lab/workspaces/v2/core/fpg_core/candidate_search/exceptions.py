"""Candidate-search exceptions exposed at the feature boundary."""


from ..exceptions import CoreError, ExecutionError


class CandidateSearchError(CoreError):
    """Base exception for candidate-search execution failures."""


class CandidateSearchStateError(CandidateSearchError, ExecutionError, RuntimeError):
    """Raised when session methods are called in an invalid order or state."""
