from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal, TypeAlias

from ..domain import FeatureExecution, FloorPlan, FloorPlanGenerationSpec, RoomId
from .config import FloorPlanSolverConfig


@dataclass(frozen=True, slots=True)
class RoomPlacementHint:
    """Room position and optional size; coordinates default to the lower-left."""

    room_id: RoomId
    x: float
    y: float
    width: float | None = None
    length: float | None = None
    position_reference: Literal["origin", "center"] = "origin"

    def __post_init__(self) -> None:
        if self.position_reference not in ("origin", "center"):
            raise ValueError("position_reference must be 'origin' or 'center'")
        if self.width is not None and self.width <= 0:
            raise ValueError("Hint width must be greater than zero")
        if self.length is not None and self.length <= 0:
            raise ValueError("Hint length must be greater than zero")


@dataclass(frozen=True, slots=True)
class FloorPlanSolveRequest:
    """Processing input for one floor-plan solve.

    ``specification``, ``candidate_hints``, and ``existing_floor_plan`` describe
    what is being processed. ``config`` controls how the solver performs that
    processing.
    """

    specification: FloorPlanGenerationSpec
    config: FloorPlanSolverConfig
    candidate_hints: tuple[RoomPlacementHint, ...] = ()
    existing_floor_plan: FloorPlan | None = None


class SolverStatus(str, Enum):
    OPTIMAL = "optimal"
    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"
    MODEL_INVALID = "model_invalid"
    UNKNOWN = "unknown"

    @property
    def has_solution(self) -> bool:
        return self in {SolverStatus.OPTIMAL, SolverStatus.FEASIBLE}


@dataclass(frozen=True, slots=True)
class SolverDiagnostics:
    raw_status: str
    wall_time_seconds: float
    objective_value: float | None
    best_objective_bound: float | None
    conflicts: int
    branches: int
    applied_hard_constraints: tuple[str, ...]
    applied_soft_constraints: tuple[str, ...]
    penalty_terms: tuple[str, ...]
    first_feasible_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class FloorPlanSolveResult:
    status: SolverStatus
    floor_plan: FloorPlan | None
    profile_name: str
    message: str

    @property
    def solved(self) -> bool:
        return self.status.has_solution and self.floor_plan is not None


FloorPlanSolveExecution: TypeAlias = FeatureExecution[
    FloorPlanSolveResult,
    SolverDiagnostics,
]


@dataclass(frozen=True, slots=True)
class InfeasibilityAnalysis:
    """Hard-only diagnostic solve; conflict keys form a sufficient, not minimal, set."""

    status: SolverStatus
    conflicting_constraints: tuple[str, ...]
    assumed_constraints: tuple[str, ...]
    always_enforced_constraints: tuple[str, ...]
    wall_time_seconds: float
    message: str
