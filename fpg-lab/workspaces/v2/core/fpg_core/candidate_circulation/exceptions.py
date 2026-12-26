"""Exceptions raised by candidate circulation refinement."""


from ..exceptions import CoreError, InvalidConfigurationError, InvalidInputError


class CandidateCirculationError(CoreError):
    """Base exception for candidate circulation failures."""


class CandidateCirculationInputError(CandidateCirculationError, InvalidInputError, ValueError):
    """Raised when the circulation input or configuration is invalid."""


class CandidateCirculationConfigurationError(CandidateCirculationError, InvalidConfigurationError):
    """Raised when circulation policy is invalid."""


class GridAlignmentError(CandidateCirculationInputError):
    """Raised when a hint point does not align with the configured grid."""


class CirculationPathNotFoundError(CandidateCirculationError):
    """Internal signal that a valid candidate has no route for a configured rule."""
