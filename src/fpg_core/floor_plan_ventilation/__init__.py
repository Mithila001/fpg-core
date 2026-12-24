"""Natural ventilation network preparation for finalized floor plans."""

from .api import prepare_airflow_network
from .config import (
    OpeningCategory,
    PassageResistanceConfig,
    PressureSolverConfig,
    VentilationConfig,
    VentilationScenario,
    WindDirection,
)
from .contracts import (
    AirflowConnection,
    AirflowNode,
    ConnectionFlowResult,
    HallwaySection,
    NodeKind,
    NodePressureResult,
    NumericalDiagnostic,
    PreparationDiagnostic,
    PreparedAirflowNetwork,
    PressureNetworkSolution,
    PressureReferenceStatus,
    ScenarioStatus,
)
from .exceptions import VentilationPreparationError
from .solver import exterior_boundary_pressures, solve_airflow_network

__all__ = [
    "AirflowConnection", "AirflowNode", "HallwaySection", "NodeKind",
    "ConnectionFlowResult", "NodePressureResult", "NumericalDiagnostic",
    "OpeningCategory", "PassageResistanceConfig", "PressureNetworkSolution",
    "PressureReferenceStatus", "PressureSolverConfig", "PreparationDiagnostic",
    "PreparedAirflowNetwork", "ScenarioStatus", "VentilationConfig",
    "VentilationPreparationError", "VentilationScenario", "WindDirection",
    "exterior_boundary_pressures", "prepare_airflow_network", "solve_airflow_network",
]
