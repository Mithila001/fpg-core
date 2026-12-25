"""Errors raised while deriving quantity geometry."""


from ..exceptions import InvalidConfigurationError, InvalidInputError


class FloorPlanQuantityError(InvalidInputError, ValueError):
    """The completed floor plan cannot be associated with physical geometry safely."""


class FloorPlanQuantityConfigurationError(InvalidConfigurationError, ValueError):
    """A required quantity or wall-analysis configuration is invalid."""
