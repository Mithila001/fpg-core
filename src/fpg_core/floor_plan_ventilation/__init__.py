"""Natural ventilation network preparation for finalized floor plans."""

from .analysis import analyze_natural_ventilation, analyze_prepared_airflow_network
from .api import prepare_airflow_network
from .config import (
    OpeningCategory,
    PassageResistanceConfig,
    PhysicalMetricsConfig,
    PressureSolverConfig,
    VentilationConfig,
    VentilationScenario,
    WindDirection,
)
from .contracts import (
    AggregatedHallwaySectionMetrics,
    AggregatedRoomPhysicalMetrics,
    AggregateMetricStatus,
    AggregateMetricSummary,
    AirflowConnection,
    AirflowNode,
    AnalysisDiagnostic,
    AnalysisStatus,
    ConnectionFlowResult,
    DirectedAirflow,
    DirectionalNodeMetrics,
    DirectionalRoomMetrics,
    DirectionalVentilationResult,
    DirectionAnalysisStatus,
    HallwaySection,
    MetricAvailability,
    NaturalVentilationAnalysis,
    NodeKind,
    NodePhysicalMetrics,
    NodePressureResult,
    NumericalDiagnostic,
    PhysicalMetricDiagnostic,
    PhysicalMetricsResult,
    PhysicalMetricsStatus,
    PreparationDiagnostic,
    PreparedAirflowNetwork,
    PressureNetworkSolution,
    PressureReferenceStatus,
    RoomPhysicalMetrics,
    ScenarioStatus,
    SourceAttributionSummary,
)
from .exceptions import (
    VentilationConfigurationError,
    VentilationExecutionError,
    VentilationInputError,
    VentilationPreparationError,
)
from .metrics import calculate_physical_metrics
from .solver import exterior_boundary_pressures, solve_airflow_network

__all__ = [
    "AggregatedHallwaySectionMetrics", "DirectionalNodeMetrics",
    "AggregateMetricStatus", "AggregateMetricSummary", "AggregatedRoomPhysicalMetrics",
    "AnalysisDiagnostic", "AnalysisStatus", "DirectionAnalysisStatus",
    "DirectionalRoomMetrics", "DirectionalVentilationResult", "NaturalVentilationAnalysis",
    "SourceAttributionSummary", "analyze_natural_ventilation",
    "analyze_prepared_airflow_network",
    "AirflowConnection", "AirflowNode", "HallwaySection", "NodeKind",
    "ConnectionFlowResult", "NodePressureResult", "NumericalDiagnostic",
    "DirectedAirflow", "MetricAvailability", "NodePhysicalMetrics",
    "OpeningCategory", "PassageResistanceConfig", "PhysicalMetricDiagnostic",
    "PhysicalMetricsConfig", "PhysicalMetricsResult", "PhysicalMetricsStatus",
    "PressureNetworkSolution",
    "PressureReferenceStatus", "PressureSolverConfig", "PreparationDiagnostic",
    "PreparedAirflowNetwork", "ScenarioStatus", "VentilationConfig",
    "RoomPhysicalMetrics", "VentilationConfigurationError", "VentilationExecutionError",
    "VentilationInputError", "VentilationPreparationError", "VentilationScenario", "WindDirection",
    "calculate_physical_metrics",
    "exterior_boundary_pressures", "prepare_airflow_network", "solve_airflow_network",
]
