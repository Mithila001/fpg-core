from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from ..exceptions import InvalidInputError


@dataclass(frozen=True, slots=True)
class WallAnalysisConfig:
    """Numerical settings used to identify shared and exterior wall spans."""

    coordinate_scale: int = 10
    tolerance: float = 1e-6

    def __post_init__(self) -> None:
        if type(self.coordinate_scale) is not int or self.coordinate_scale < 1:
            raise ValueError("coordinate_scale must be a positive integer")
        if not isfinite(self.tolerance) or self.tolerance <= 0:
            raise ValueError("tolerance must be finite and positive")


class WallAnalysisError(InvalidInputError, ValueError):
    """Raised when wall topology cannot be derived from a floor plan."""
