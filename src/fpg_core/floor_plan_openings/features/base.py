from __future__ import annotations

from typing import Protocol

from ...domain import PreparedFloorPlan
from ..config import FloorPlanOpeningsConfig
from ..domain import OpeningDemand


class OpeningFeature(Protocol):
    feature_id: str

    def build_demands(
        self,
        prepared: PreparedFloorPlan,
        config: FloorPlanOpeningsConfig,
    ) -> tuple[OpeningDemand, ...]: ...
