from ..exceptions import (
    CoreError,
    ExecutionError,
    InvalidConfigurationError,
    InvalidInputError,
)


class PostProcessingError(CoreError):
    """Base error for the standalone post-processing component."""

    code = "post_processing_error"


class ConfigurationError(PostProcessingError, InvalidConfigurationError):
    code = "invalid_configuration"


class ValidationError(PostProcessingError, InvalidInputError):
    code = "validation_failed"


class ProcessorError(PostProcessingError, ExecutionError):
    code = "processor_failed"


class RollbackError(PostProcessingError, ExecutionError):
    code = "rollback_failed"
