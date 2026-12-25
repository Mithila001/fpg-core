from ..exceptions import InvalidInputError


class VentilationPreparationError(InvalidInputError, ValueError):
    """The finalized plan cannot be represented as an unambiguous airflow network."""
