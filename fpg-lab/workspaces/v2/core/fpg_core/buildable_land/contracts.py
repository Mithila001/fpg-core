from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..domain import (
    BuildableLand,
    BuildableSpaceRequestData,
    EdgeClassification,
    NormalizedLand,
)
from .config import BuildableLandConfig


@dataclass(frozen=True, slots=True)
class BuildableLandInput:
    """Request-specific land data plus reusable buildable-land configuration."""

    request: BuildableSpaceRequestData
    config: BuildableLandConfig

    def __post_init__(self) -> None:
        if not isinstance(self.request, BuildableSpaceRequestData):
            raise TypeError("request must be a BuildableSpaceRequestData instance.")
        if not isinstance(self.config, BuildableLandConfig):
            raise TypeError("config must be a BuildableLandConfig instance.")


class BuildableLandStatus(StrEnum):
    COMPLETED = "completed"
    NO_BUILDABLE_LAND = "no_buildable_land"


@dataclass(frozen=True, slots=True)
class BuildableLandResult:
    """Buildable land or a valid request whose setbacks leave no area."""

    buildable_land: BuildableLand | None
    normalized_land: NormalizedLand
    status: BuildableLandStatus = BuildableLandStatus.COMPLETED
    outcome_message: str | None = None

    def __post_init__(self) -> None:
        if self.buildable_land is not None and not isinstance(self.buildable_land, BuildableLand):
            raise TypeError("buildable_land must be a BuildableLand instance or None.")
        if not isinstance(self.normalized_land, NormalizedLand):
            raise TypeError("normalized_land must be a NormalizedLand instance.")
        if not isinstance(self.status, BuildableLandStatus):
            raise TypeError("status must be a BuildableLandStatus.")
        if (self.status is BuildableLandStatus.COMPLETED) != (self.buildable_land is not None):
            raise ValueError("completed results require buildable land, and unsuccessful results must omit it.")


@dataclass(frozen=True, slots=True)
class BuildableLandDetails:
    """Optional details for land-side classification information."""

    edge_classifications: tuple[EdgeClassification, ...]

    def __post_init__(self) -> None:
        classifications = tuple(self.edge_classifications)
        if any(not isinstance(item, EdgeClassification) for item in classifications):
            raise TypeError(
                "Every edge classification must be an EdgeClassification instance."
            )
        object.__setattr__(self, "edge_classifications", classifications)


__all__ = [
    "BuildableLandStatus",
    "BuildableLandDetails",
    "BuildableLandInput",
    "BuildableLandResult",
]
