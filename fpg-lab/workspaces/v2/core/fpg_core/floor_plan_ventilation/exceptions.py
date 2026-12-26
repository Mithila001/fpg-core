from ..exceptions import ExecutionError, InvalidConfigurationError, InvalidInputError


class VentilationPreparationError(InvalidInputError, ValueError):
    """The finalized plan cannot be represented as an unambiguous airflow network."""


class VentilationInputError(InvalidInputError, ValueError):
    """Supplied floor-plan data violates the ventilation input contract."""


class VentilationConfigurationError(InvalidConfigurationError, ValueError):
    """A required ventilation or wall-analysis configuration is invalid."""


class VentilationExecutionError(ExecutionError, RuntimeError):
    """Unexpected failure while preparing or analyzing airflow."""
