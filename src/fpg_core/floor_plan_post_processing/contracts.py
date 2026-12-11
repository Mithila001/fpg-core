from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, TypeAlias

from ..domain import (
    ExecutionMode,
    FeatureExecution,
    FloorPlan,
    FloorPlanGenerationSpec,
    Polygon,
    RoomId,
)
from ..floor_plan_solver import FloorPlanSolverConfig
from .config import FloorPlanPostProcessingConfig, NumericPolicy


class PipelineStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"


class ProcessorStatus(str, Enum):
    CHANGED = "changed"
    NO_CHANGE = "no_change"
    NOT_APPLICABLE = "not_applicable"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class ProcessorOutcome:
    status: ProcessorStatus
    message: str
    affected_room_ids: tuple[RoomId, ...] = ()
    identity_redirects: Mapping[RoomId, RoomId] = field(default_factory=dict)
    metrics: Mapping[str, int | float | str | bool] = field(default_factory=dict)
    diagnostics: tuple[RepairDiagnostic, ...] = ()


@dataclass(frozen=True)
class RepairDiagnostic:
    kind: str
    room_id: RoomId | None = None
    bounds: tuple[float, float, float, float] | None = None
    detail: str = ""
    geometry: tuple[tuple[float, float], ...] = ()
    associated_room_ids: tuple[RoomId, ...] = ()
    shared_walls: tuple[tuple[RoomId, tuple[tuple[float, float], ...]], ...] = ()
    metrics: Mapping[str, int | float | str | bool] = field(default_factory=dict)


@dataclass(frozen=True)
class ProcessingFailure:
    code: str
    message: str
    processor_id: str | None = None


@dataclass(frozen=True)
class ProcessorExecution:
    processor_id: str
    status: ProcessorStatus
    duration_ms: float
    rolled_back: bool = False
    outcome: ProcessorOutcome | None = None
    failure: ProcessingFailure | None = None


@dataclass(frozen=True)
class PostProcessingRequest:
    """Processing input for one post-processing execution.

    ``floor_plan`` and ``specification`` describe what is being processed.
    ``config`` controls how the post-processing pipeline performs that work.
    """

    floor_plan: FloorPlan
    config: FloorPlanPostProcessingConfig
    specification: FloorPlanGenerationSpec | None = None
    solver_config: FloorPlanSolverConfig | None = None


@dataclass(frozen=True)
class PostProcessingContext:
    mode: ExecutionMode
    specification: FloorPlanGenerationSpec | None
    floor_boundary: Polygon
    numeric: NumericPolicy
    profile_name: str
    solver_config: FloorPlanSolverConfig | None = None


@dataclass(frozen=True)
class PostProcessingResult:
    status: PipelineStatus
    floor_plan: FloorPlan
    failure: ProcessingFailure | None = None


@dataclass(frozen=True)
class PostProcessingDetails:
    executions: tuple[ProcessorExecution, ...]


PostProcessingExecution: TypeAlias = FeatureExecution[
    PostProcessingResult,
    PostProcessingDetails,
]


class FloorPlanProcessor(ABC):
    processor_id: ClassVar[str]
    description: ClassVar[str]
    config_type: ClassVar[type]
    prerequisites: ClassVar[tuple[str, ...]] = ()

    def is_applicable(
        self, floor_plan: FloorPlan, context: PostProcessingContext, config: object
    ) -> tuple[bool, str]:
        return True, "applicable"

    @abstractmethod
    def process(
        self, floor_plan: FloorPlan, context: PostProcessingContext, config: object
    ) -> ProcessorOutcome:
        raise NotImplementedError
