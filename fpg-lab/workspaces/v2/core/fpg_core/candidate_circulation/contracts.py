from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..domain import (
    CandidateMap,
    CandidatePoint,
    FinalCirculation,
    HallwayClassification,
    ResolvedCandidateGrid,
    RoomRelationSpec,
)
from .config import CandidateCirculationConfig
from .domain import (
    HallwayConsolidationAttemptDetails,
    HallwayTrafficDetails,
    RemovedHallwayPointDetails,
    RoutingPassDetails,
)


@dataclass(frozen=True, slots=True)
class CandidateCirculationInput:
    """Candidate map and reusable circulation policy."""

    candidate: CandidateMap
    config: CandidateCirculationConfig
    room_relations: tuple[RoomRelationSpec, ...] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.candidate, CandidateMap):
            raise TypeError("candidate must be a CandidateMap instance.")
        if not isinstance(self.config, CandidateCirculationConfig):
            raise TypeError("config must be a CandidateCirculationConfig instance.")
        if self.room_relations is not None:
            relations = tuple(self.room_relations)
            if any(
                not isinstance(relation, RoomRelationSpec) for relation in relations
            ):
                raise TypeError("room_relations must contain RoomRelationSpec values.")
            object.__setattr__(self, "room_relations", relations)

    @property
    def points(self) -> tuple[CandidatePoint, ...]:
        return self.candidate.points

    @property
    def grid(self) -> ResolvedCandidateGrid:
        return self.candidate.grid


class CandidateCirculationStatus(StrEnum):
    COMPLETED = "completed"
    NO_FEASIBLE_CIRCULATION = "no_feasible_circulation"


@dataclass(frozen=True, slots=True)
class CandidateCirculationResult:
    """Essential result with cleaned candidate and hallway traffic tags."""

    candidate: CandidateMap
    hallway_classifications: tuple[HallwayClassification, ...] = ()
    final_circulation: FinalCirculation | None = None
    status: CandidateCirculationStatus = CandidateCirculationStatus.COMPLETED
    outcome_message: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.candidate, CandidateMap):
            raise TypeError("candidate must be a CandidateMap instance.")
        if not isinstance(self.status, CandidateCirculationStatus):
            raise TypeError("status must be a CandidateCirculationStatus.")
        if self.outcome_message is not None and not isinstance(self.outcome_message, str):
            raise TypeError("outcome_message must be a string or None.")

        classifications = tuple(self.hallway_classifications)
        if self.final_circulation is not None and not isinstance(
            self.final_circulation, FinalCirculation
        ):
            raise TypeError("final_circulation must be a FinalCirculation instance.")
        if any(not isinstance(item, HallwayClassification) for item in classifications):
            raise TypeError(
                "Every hallway classification must be a HallwayClassification."
            )
        identities = [(item.room_id, item.hint_index) for item in classifications]
        if len(identities) != len(set(identities)):
            raise ValueError("Hallway classifications must have unique identities.")
        object.__setattr__(self, "hallway_classifications", classifications)

    @property
    def points(self) -> tuple[CandidatePoint, ...]:
        return self.candidate.points

    @property
    def grid(self) -> ResolvedCandidateGrid:
        return self.candidate.grid


@dataclass(frozen=True, slots=True)
class CandidateCirculationDetails:
    """Optional details for route efficiency, hallway traffic, and removal data."""

    circulation_efficiency_score: float
    routing_pass_count: int
    grid_node_count: int
    passes: tuple[RoutingPassDetails, ...]
    final_hallway_traffic: tuple[HallwayTrafficDetails, ...]
    removed_hallway_points: tuple[RemovedHallwayPointDetails, ...]
    hallway_consolidation_attempts: tuple[HallwayConsolidationAttemptDetails, ...]
