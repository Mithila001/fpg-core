"""Exceptions raised by candidate circulation refinement."""


from ..exceptions import CoreError, ExecutionError, InvalidInputError


class CandidateCirculationError(CoreError):
    """Base exception for candidate circulation failures."""


class CandidateCirculationInputError(CandidateCirculationError, InvalidInputError, ValueError):
    """Raised when the circulation input or configuration is invalid."""


class GridAlignmentError(CandidateCirculationInputError):
    """Raised when a hint point does not align with the configured grid."""


class CirculationPathNotFoundError(CandidateCirculationError, ExecutionError):
    """Raised when a configured route cannot be resolved on the grid."""
