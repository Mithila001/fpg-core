from ..exceptions import (
    CoreError,
    ExecutionError,
    InvalidConfigurationError,
    InvalidInputError,
)


class FloorPlanSolverError(CoreError):
    """Base exception for invalid solver input or configuration."""


class InvalidSpecificationError(FloorPlanSolverError, InvalidInputError):
    """Raised when the generation specification cannot form a valid model."""


class InvalidProfileError(FloorPlanSolverError, InvalidConfigurationError):
    """Raised when a generation profile is invalid."""


class MissingSeedError(FloorPlanSolverError, InvalidInputError):
    """Raised when a profile requires seed data that was not supplied."""


class UnknownConstraintError(InvalidProfileError):
    """Raised when a supplied profile refers to an unregistered constraint."""


class InvalidSolverModelError(FloorPlanSolverError, ExecutionError):
    """Raised when a generated model is structurally invalid or cannot be extracted."""
