"""Errors raised while deriving quantity geometry."""


from ..exceptions import InvalidInputError


class FloorPlanQuantityError(InvalidInputError, ValueError):
    """The completed floor plan cannot be associated with physical geometry safely."""
