"""Prepared airflow network contracts; no pressure solving occurs here."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..domain import Point, Polygon, RoomId, RoomType
from .config import OpeningCategory, VentilationConfig, VentilationScenario, WindDirection


class NodeKind(StrEnum):
    ROOM = "room"
    HALLWAY_SECTION = "hallway_section"
    EXTERIOR = "exterior"


@dataclass(frozen=True, slots=True)
class AirflowNode:
    id: str
    kind: NodeKind
    room_id: RoomId | None
    room_type: RoomType | None
    geometry: Polygon | None
    volume_m3: float | None
    area_m2: float | None
    section_index: int | None = None
    exposure_directions: tuple[WindDirection, ...] = ()


@dataclass(frozen=True, slots=True)
class AirflowConnection:
    id: str
    start_node_id: str
    end_node_id: str
    category: OpeningCategory
    opening_id: str | None
    width_m: float
    height_m: float
    physical_area_m2: float
    availability_factor: float
    effective_area_m2: float
    discharge_coefficient: float | None
    passage_resistance_coefficient: float | None
    bend_count: int
    orientation: WindDirection | None
    geometry: tuple[Point, Point] | None
    is_virtual: bool = False
    is_synthetic: bool = False
    passage_length_m: float | None = None


@dataclass(frozen=True, slots=True)
class PreparationDiagnostic:
    code: str
    message: str
    opening_id: str | None = None
    room_id: RoomId | None = None


@dataclass(frozen=True, slots=True)
class PreparedAirflowNetwork:
    nodes: tuple[AirflowNode, ...]
    connections: tuple[AirflowConnection, ...]
    diagnostics: tuple[PreparationDiagnostic, ...]
    project_units_per_meter: int
    preparation_config: VentilationConfig | None = None

    def node_by_id(self) -> dict[str, AirflowNode]:
        return {node.id: node for node in self.nodes}


class ScenarioStatus(StrEnum):
    CONVERGED = "converged"
    ZERO_WIND = "zero_wind"
    ZERO_FLOW = "zero_flow"
    UNREFERENCED = "unreferenced"
    FAILED = "failed"


class PressureReferenceStatus(StrEnum):
    PRESCRIBED_EXTERIOR = "prescribed_exterior"
    SOLVED = "solved"
    EQUILIBRIUM = "equilibrium"
    UNREFERENCED = "unreferenced"
    NUMERICAL_FAILURE = "numerical_failure"


@dataclass(frozen=True, slots=True)
class NodePressureResult:
    node_id: str
    room_id: RoomId | None
    pressure_pa: float | None
    pressure_reference: PressureReferenceStatus
    conservation_residual_m3_s: float | None


@dataclass(frozen=True, slots=True)
class ConnectionFlowResult:
    connection_id: str
    start_node_id: str
    end_node_id: str
    effective_area_m2: float
    pressure_difference_pa: float | None
    airflow_m3_s: float | None
    active: bool


@dataclass(frozen=True, slots=True)
class NumericalDiagnostic:
    code: str
    message: str
    node_ids: tuple[str, ...] = ()
    connection_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PressureNetworkSolution:
    wind_direction: WindDirection
    reference_wind_speed_mps: float
    scenario: VentilationScenario
    status: ScenarioStatus
    iterations: int
    maximum_conservation_residual_m3_s: float | None
    nodes: tuple[NodePressureResult, ...]
    connections: tuple[ConnectionFlowResult, ...]
    diagnostics: tuple[NumericalDiagnostic, ...]


@dataclass(frozen=True, slots=True)
class HallwaySection:
    room_id: RoomId
    index: int
    geometry: Polygon
    area_m2: float
    centroid: Point

