from ..exceptions import (
    CoreError,
    ExecutionError,
    InvalidConfigurationError,
    InvalidInputError,
)


class OpeningGenerationError(CoreError):
    """Base class for opening-generation failures."""


class OpeningConfigurationError(OpeningGenerationError, InvalidConfigurationError):
    """Raised for programmer-facing configuration or registry errors."""


class OpeningInputError(OpeningGenerationError, InvalidInputError):
    """Raised when a floor plan cannot be analyzed safely."""


class OpeningExtractionError(OpeningGenerationError, ExecutionError):
    """Raised when a solved model cannot be converted safely."""


class OpeningModelError(OpeningGenerationError, ExecutionError):
    """Raised when the generated optimization model is invalid."""
