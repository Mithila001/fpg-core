from __future__ import annotations

from ..domain import BuildableSpaceErrorCode
from ..exceptions import (
    CoreError,
    ExecutionError,
    InvalidConfigurationError,
    InvalidInputError,
)


class BuildableLandError(CoreError):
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


class BuildableLandInputError(BuildableLandError, InvalidInputError):
    """The supplied land request violates the buildable-land contract."""


class BuildableLandConfigurationError(BuildableLandError, InvalidConfigurationError):
    """The supplied buildable-land configuration is invalid."""


class BuildableLandExecutionError(BuildableLandError, ExecutionError):
    """Buildable-land geometry could not be computed or validated."""
