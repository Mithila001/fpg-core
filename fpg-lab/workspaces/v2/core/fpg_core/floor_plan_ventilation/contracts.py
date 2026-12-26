"""Prepared airflow network contracts; no pressure solving occurs here."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..domain import Point, Polygon, RoomId, RoomType
from .config import (
    OpeningCategory,
    PressureSolverConfig,
    VentilationConfig,
    VentilationScenario,
    WindDirection,
)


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


class MetricAvailability(StrEnum):
    AVAILABLE = "available"
    STAGNANT = "stagnant"
    FAILED = "failed"


class PhysicalMetricsStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class DirectedAirflow:
    connection_id: str
    source_node_id: str
    target_node_id: str
    airflow_m3_s: float
    opening_id: str | None
    is_virtual: bool
    outdoor_source: bool


@dataclass(frozen=True, slots=True)
class NodePhysicalMetrics:
    node_id: str
    room_id: RoomId
    room_type: RoomType
    volume_m3: float | None
    incoming_airflow_m3_s: float | None
    outgoing_airflow_m3_s: float | None
    direct_outdoor_inflow_m3_s: float | None
    enclosed_room_inflow_m3_s: float | None
    outgoing_exterior_airflow_m3_s: float | None
    total_ach: float | None
    direct_outdoor_ach: float | None
    mean_air_age_s: float | None
    age_based_ach: float | None
    incoming_source_fractions: tuple[tuple[RoomType, float | None], ...]
    outgoing_source_fractions: tuple[tuple[RoomType, float | None], ...]
    metric_status: MetricAvailability
    air_age_status: MetricAvailability
    source_status: MetricAvailability


@dataclass(frozen=True, slots=True)
class RoomPhysicalMetrics:
    room_id: RoomId
    room_type: RoomType
    section_node_ids: tuple[str, ...]
    volume_m3: float | None
    incoming_airflow_m3_s: float | None
    outgoing_airflow_m3_s: float | None
    direct_outdoor_inflow_m3_s: float | None
    enclosed_room_inflow_m3_s: float | None
    outgoing_exterior_airflow_m3_s: float | None
    total_ach: float | None
    direct_outdoor_ach: float | None
    mean_air_age_s: float | None
    age_based_ach: float | None
    incoming_source_fractions: tuple[tuple[RoomType, float | None], ...]
    outgoing_source_fractions: tuple[tuple[RoomType, float | None], ...]
    metric_status: MetricAvailability
    air_age_status: MetricAvailability
    source_status: MetricAvailability


@dataclass(frozen=True, slots=True)
class PhysicalMetricDiagnostic:
    code: str
    message: str
    room_id: RoomId | None = None
    node_ids: tuple[str, ...] = ()
    connection_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PhysicalMetricsResult:
    pressure_solution: PressureNetworkSolution
    numerical_diagnostics: tuple[NumericalDiagnostic, ...]
    status: PhysicalMetricsStatus
    airflows: tuple[DirectedAirflow, ...]
    nodes: tuple[NodePhysicalMetrics, ...]
    rooms: tuple[RoomPhysicalMetrics, ...]
    diagnostics: tuple[PhysicalMetricDiagnostic, ...]


class AnalysisStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    FAILED = "failed"


class DirectionAnalysisStatus(StrEnum):
    COMPLETE = "complete"
    FAILED = "failed"


class AggregateMetricStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class DirectionalVentilationResult:
    wind_direction: WindDirection
    weight: float
    pressure_solution: PressureNetworkSolution
    physical_metrics: PhysicalMetricsResult | None
    status: DirectionAnalysisStatus
    duration_s: float
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AggregateMetricSummary:
    weighted_mean: float | None
    minimum: float | None
    maximum: float | None
    minimum_direction: WindDirection | None
    maximum_direction: WindDirection | None
    coverage_weight: float
    status: AggregateMetricStatus
    weighted_mean_unbounded: bool = False
    maximum_unbounded: bool = False


@dataclass(frozen=True, slots=True)
class SourceAttributionSummary:
    source_type: RoomType
    conditional_weighted_mean_fraction: float | None
    maximum_fraction: float | None
    maximum_direction: WindDirection | None
    coverage_weight: float
    status: AggregateMetricStatus


@dataclass(frozen=True, slots=True)
class DirectionalRoomMetrics:
    wind_direction: WindDirection
    weight: float
    metrics: RoomPhysicalMetrics | None


@dataclass(frozen=True, slots=True)
class DirectionalNodeMetrics:
    wind_direction: WindDirection
    weight: float
    metrics: NodePhysicalMetrics | None


@dataclass(frozen=True, slots=True)
class AggregatedRoomPhysicalMetrics:
    room_id: RoomId
    room_type: RoomType
    section_node_ids: tuple[str, ...]
    section_geometries: tuple[tuple[str, Polygon | None], ...]
    directional_metrics: tuple[DirectionalRoomMetrics, ...]
    metric_summaries: tuple[tuple[str, AggregateMetricSummary], ...]
    source_attribution: tuple[SourceAttributionSummary, ...]
    stagnant_directions: tuple[WindDirection, ...]
    failed_directions: tuple[WindDirection, ...]
    status: AggregateMetricStatus


@dataclass(frozen=True, slots=True)
class AggregatedHallwaySectionMetrics:
    node_id: str
    room_id: RoomId
    room_type: RoomType
    geometry: Polygon | None
    directional_metrics: tuple[DirectionalNodeMetrics, ...]
    metric_summaries: tuple[tuple[str, AggregateMetricSummary], ...]
    source_attribution: tuple[SourceAttributionSummary, ...]
    stagnant_directions: tuple[WindDirection, ...]
    failed_directions: tuple[WindDirection, ...]
    status: AggregateMetricStatus


@dataclass(frozen=True, slots=True)
class AnalysisDiagnostic:
    code: str
    message: str
    wind_direction: WindDirection | None = None
    room_id: RoomId | None = None
    node_ids: tuple[str, ...] = ()
    connection_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class NaturalVentilationAnalysis:
    status: AnalysisStatus
    scenario: VentilationScenario
    ventilation_config: VentilationConfig
    solver_config: PressureSolverConfig
    prepared_network: PreparedAirflowNetwork
    directional_weights: tuple[tuple[WindDirection, float], ...]
    directions: tuple[DirectionalVentilationResult, ...]
    rooms: tuple[AggregatedRoomPhysicalMetrics, ...]
    hallway_sections: tuple[AggregatedHallwaySectionMetrics, ...]
    diagnostics: tuple[AnalysisDiagnostic, ...]
    preparation_duration_s: float
    directional_analysis_duration_s: float
    total_duration_s: float


@dataclass(frozen=True, slots=True)
class HallwaySection:
    room_id: RoomId
    index: int
    geometry: Polygon
    area_m2: float
    centroid: Point

