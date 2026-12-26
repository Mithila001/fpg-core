from __future__ import annotations

from ..domain import BuildableSpaceErrorCode
from ..exceptions import (
    CoreError,
    ExecutionError,
    InvalidConfigurationError,
    InvalidInputError,
)


class UsableLandError(CoreError):
    def __init__(
        self,
        code: BuildableSpaceErrorCode,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class UsableLandInputError(UsableLandError, InvalidInputError):
    """The supplied usable-land input violates its feature contract."""


class UsableLandConfigurationError(UsableLandError, InvalidConfigurationError):
    """The supplied usable-land configuration is invalid."""


class UsableLandExecutionError(UsableLandError, ExecutionError):
    """The usable-land search could not complete or validate its geometry."""
