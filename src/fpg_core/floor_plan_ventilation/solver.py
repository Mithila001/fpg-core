"""Single-direction wind pressure and airflow network solution."""

from __future__ import annotations

from collections import deque
from math import hypot, isfinite, sqrt

import numpy as np

from .config import (
    PhysicalMetricsConfig,
    PressureSolverConfig,
    VentilationConfig,
    WindDirection,
)
from .contracts import (
    AirflowConnection,
    ConnectionFlowResult,
    NodeKind,
    NodePressureResult,
    NumericalDiagnostic,
    PreparedAirflowNetwork,
    PressureNetworkSolution,
    PressureReferenceStatus,
    ScenarioStatus,
)

_DIRECTION_VECTORS: dict[WindDirection, tuple[float, float]] = {
    WindDirection.FRONT: (0.0, -1.0),
    WindDirection.FRONT_LEFT: (-sqrt(0.5), -sqrt(0.5)),
    WindDirection.LEFT: (-1.0, 0.0),
    WindDirection.BACK_LEFT: (-sqrt(0.5), sqrt(0.5)),
    WindDirection.BACK: (0.0, 1.0),
    WindDirection.BACK_RIGHT: (sqrt(0.5), sqrt(0.5)),
    WindDirection.RIGHT: (1.0, 0.0),
    WindDirection.FRONT_RIGHT: (sqrt(0.5), -sqrt(0.5)),
}


def _pressure_coefficient(
    outward: WindDirection, source: WindDirection, config: VentilationConfig
) -> float:
    ox, oy = _DIRECTION_VECTORS[outward]
    sx, sy = _DIRECTION_VECTORS[source]
    cosine = max(-1.0, min(1.0, ox * sx + oy * sy))
    if cosine >= 0:
        return config.side_facing_pressure_coefficient + (
            config.wind_facing_pressure_coefficient - config.side_facing_pressure_coefficient
        ) * cosine**2
    return config.side_facing_pressure_coefficient + (
        config.opposite_facing_pressure_coefficient - config.side_facing_pressure_coefficient
    ) * cosine**2


def exterior_boundary_pressures(
    network: PreparedAirflowNetwork,
    wind_direction: WindDirection,
    config: VentilationConfig,
) -> dict[str, float]:
    """Return prescribed gauge pressures by exterior node identity in pascals."""
    if not isinstance(wind_direction, WindDirection):
        raise TypeError("wind_direction must be a WindDirection")
    dynamic_pressure = 0.5 * config.air_density_kg_m3 * config.reference_wind_speed_mps**2
    if not isfinite(dynamic_pressure):
        raise ValueError("wind pressure scale is not finite")
    if dynamic_pressure == 0:
        return {node.id: 0.0 for node in network.nodes if node.kind is NodeKind.EXTERIOR}

    pressures: dict[str, float] = {}
    for node in network.nodes:
        if node.kind is not NodeKind.EXTERIOR:
            continue
        if node.room_id is not None:
            directions = node.exposure_directions
        else:
            directions = tuple(
                connection.orientation
                for connection in network.connections
                if connection.orientation is not None
                and node.id in (connection.start_node_id, connection.end_node_id)
            )
        if directions:
            coefficients = [
                _pressure_coefficient(direction, wind_direction, config)
                for direction in directions
            ]
            pressures[node.id] = dynamic_pressure * sum(coefficients) / len(coefficients)
    if any(not isfinite(value) for value in pressures.values()):
        raise ValueError("an exterior boundary pressure is not finite")
    return pressures


def _effective_area(connection: AirflowConnection, config: VentilationConfig) -> float:
    if connection.is_virtual:
        value = connection.physical_area_m2
    else:
        value = connection.physical_area_m2 * config.availability_factor(connection.category)
    if not isfinite(value) or value < 0:
        raise ValueError(f"connection {connection.id} has invalid effective area")
    return value


def _flow_and_derivative(
    pressure_difference: float, coefficient: float, regularization_pa: float
) -> tuple[float, float]:
    # This smooth odd approximation is exact in the limit |dP| >> epsilon.
    scale = hypot(pressure_difference, regularization_pa)
    ratio = pressure_difference / scale
    flow = coefficient * pressure_difference / sqrt(scale)
    derivative = coefficient / sqrt(scale) * (1.0 - 0.5 * ratio**2)
    return flow, derivative


def _passage_coefficient(
    connection: AirflowConnection,
    config: VentilationConfig,
    air_density: float,
) -> float:
    if connection.passage_length_m is None or connection.passage_length_m <= 0:
        raise ValueError(f"virtual passage {connection.id} has no positive length")
    width, height = connection.width_m, connection.height_m
    if not all(isfinite(value) and value > 0 for value in (width, height)):
        raise ValueError(f"virtual passage {connection.id} has invalid cross-section")
    hydraulic_diameter = 2.0 * width * height / (width + height)
    friction = config.passage_resistance.coefficient
    if friction is None or not isfinite(friction) or friction <= 0:
        raise ValueError(f"virtual passage {connection.id} has invalid friction coefficient")
    loss_coefficient = (
        friction * connection.passage_length_m / hydraulic_diameter
        + config.passage_resistance.bend_coefficient * connection.bend_count
    )
    if not isfinite(loss_coefficient) or loss_coefficient <= 0:
        raise ValueError(f"virtual passage {connection.id} has non-positive loss coefficient")
    coefficient = connection.physical_area_m2 * sqrt(2.0 / (air_density * loss_coefficient))
    if not isfinite(coefficient) or coefficient <= 0:
        raise ValueError(f"virtual passage {connection.id} has invalid flow coefficient")
    return coefficient


def _components(
    node_ids: tuple[str, ...], connections: tuple[AirflowConnection, ...], active: dict[str, bool]
) -> tuple[tuple[str, ...], ...]:
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    for connection in connections:
        if active[connection.id]:
            adjacency[connection.start_node_id].append(connection.end_node_id)
            adjacency[connection.end_node_id].append(connection.start_node_id)
    result = []
    unseen = set(node_ids)
    while unseen:
        first = min(unseen)
        queue = deque([first])
        unseen.remove(first)
        component = []
        while queue:
            node_id = queue.popleft()
            component.append(node_id)
            for neighbor in adjacency[node_id]:
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    queue.append(neighbor)
        result.append(tuple(sorted(component)))
    return tuple(result)


def _residual_and_jacobian(
    pressures: np.ndarray,
    unknown_indexes: dict[str, int],
    component_connections: tuple[AirflowConnection, ...],
    fixed_pressures: dict[str, float],
    coefficients: dict[str, float],
    regularization_pa: float,
) -> tuple[np.ndarray, np.ndarray, dict[str, float], np.ndarray]:
    count = len(unknown_indexes)
    residual = np.zeros(count, dtype=float)
    jacobian = np.zeros((count, count), dtype=float)
    incident_flow = np.zeros(count, dtype=float)
    flows: dict[str, float] = {}
    for connection in component_connections:
        start_pressure = (
            pressures[unknown_indexes[connection.start_node_id]]
            if connection.start_node_id in unknown_indexes
            else fixed_pressures[connection.start_node_id]
        )
        end_pressure = (
            pressures[unknown_indexes[connection.end_node_id]]
            if connection.end_node_id in unknown_indexes
            else fixed_pressures[connection.end_node_id]
        )
        flow, derivative = _flow_and_derivative(
            start_pressure - end_pressure,
            coefficients[connection.id],
            regularization_pa,
        )
        flows[connection.id] = flow
        start_index = unknown_indexes.get(connection.start_node_id)
        end_index = unknown_indexes.get(connection.end_node_id)
        if start_index is not None:
            residual[start_index] += flow
            incident_flow[start_index] += abs(flow)
            jacobian[start_index, start_index] += derivative
            if end_index is not None:
                jacobian[start_index, end_index] -= derivative
        if end_index is not None:
            residual[end_index] -= flow
            incident_flow[end_index] += abs(flow)
            jacobian[end_index, end_index] += derivative
            if start_index is not None:
                jacobian[end_index, start_index] -= derivative
    return residual, jacobian, flows, incident_flow


def _solve_component(
    component: tuple[str, ...],
    internal_ids: tuple[str, ...],
    component_connections: tuple[AirflowConnection, ...],
    boundary_pressures: dict[str, float],
    coefficients: dict[str, float],
    solver: PressureSolverConfig,
) -> tuple[dict[str, float] | None, int, dict[str, float] | None, str | None]:
    unknown_indexes = {node_id: index for index, node_id in enumerate(internal_ids)}
    external_values = [boundary_pressures[node_id] for node_id in component if node_id in boundary_pressures]
    fixed_pressures = {node_id: boundary_pressures[node_id] for node_id in component if node_id in boundary_pressures}
    lower, upper = min(external_values), max(external_values)
    pressures = np.full(len(internal_ids), sum(external_values) / len(external_values), dtype=float)
    iterations = 0
    conservation_limit = PhysicalMetricsConfig().conservation_residual_tolerance_m3_s

    def evaluate(values: np.ndarray):
        return _residual_and_jacobian(
            values, unknown_indexes, component_connections, fixed_pressures,
            coefficients, solver.pressure_regularization_pa,
        )

    for iteration in range(solver.max_iterations + 1):
        residual, jacobian, flows, incident = evaluate(pressures)
        # A converged pressure solution must also pass default physical metrics validation.
        tolerance = np.minimum(
            solver.absolute_airflow_tolerance_m3_s + solver.relative_airflow_tolerance * incident,
            conservation_limit,
        )
        if np.all(np.abs(residual) <= tolerance):
            return dict(zip(internal_ids, map(float, pressures), strict=True)), iterations, dict(zip(internal_ids, map(float, residual), strict=True)), None
        if iteration == solver.max_iterations:
            return None, iterations, dict(zip(internal_ids, map(float, residual), strict=True)), "maximum_iterations"
        diagonal = np.diag(jacobian)
        if not np.all(np.isfinite(diagonal)) or np.any(diagonal <= 0):
            return None, iterations, dict(zip(internal_ids, map(float, residual), strict=True)), "invalid_jacobian_scale"
        scale = np.sqrt(diagonal)
        scaled_jacobian = jacobian / np.outer(scale, scale)
        try:
            scaled_update = np.linalg.solve(scaled_jacobian, -residual / scale)
        except np.linalg.LinAlgError:
            return None, iterations, dict(zip(internal_ids, map(float, residual), strict=True)), "singular_jacobian"
        update = scaled_update / scale
        if not np.all(np.isfinite(update)):
            return None, iterations, dict(zip(internal_ids, map(float, residual), strict=True)), "invalid_newton_update"
        old_norm = float(np.max(np.abs(residual)))
        damping = 1.0
        accepted = False
        while damping >= solver.minimum_damping:
            candidate = np.clip(pressures + damping * update, lower, upper)
            candidate_residual, _, _, _ = evaluate(candidate)
            candidate_norm = float(np.max(np.abs(candidate_residual)))
            if isfinite(candidate_norm) and candidate_norm < old_norm:
                pressures = candidate
                accepted = True
                break
            damping *= 0.5
        iterations += 1
        if not accepted:
            return None, iterations, dict(zip(internal_ids, map(float, residual), strict=True)), "line_search_failed"
    return None, iterations, None, "solver_failed"


def solve_airflow_network(
    network: PreparedAirflowNetwork,
    wind_direction: WindDirection,
    config: VentilationConfig | None = None,
    solver_config: PressureSolverConfig | None = None,
) -> PressureNetworkSolution:
    """Solve one wind direction without changing the reusable prepared network.

    Positive connection flow is from ``start_node_id`` to ``end_node_id``.
    """
    if not isinstance(network, PreparedAirflowNetwork):
        raise TypeError("network must be a PreparedAirflowNetwork")
    config = (network.preparation_config or VentilationConfig()) if config is None else config
    solver_config = PressureSolverConfig() if solver_config is None else solver_config
    if not isinstance(config, VentilationConfig) or not isinstance(solver_config, PressureSolverConfig):
        raise TypeError("config and solver_config must be their ventilation configuration types")
    if not isinstance(wind_direction, WindDirection):
        raise TypeError("wind_direction must be a WindDirection")

    if config.project_units_per_meter != network.project_units_per_meter:
        raise ValueError("solver unit scale differs from prepared network")
    prepared_config = network.preparation_config
    if prepared_config is not None:
        geometry_fields = (
            "ceiling_height_m", "standard_door_height_m", "cased_opening_height_m",
            "general_window_height_m", "bathroom_window_height_m",
            "open_garage_entrance_height_m", "max_straight_hallway_section_length_m",
        )
        if any(getattr(config, name) != getattr(prepared_config, name) for name in geometry_fields):
            raise ValueError("geometry configuration differs from prepared network; prepare it again")

    nodes = network.node_by_id()
    if len(nodes) != len(network.nodes):
        raise ValueError("prepared network contains duplicate node identities")
    connection_ids = [connection.id for connection in network.connections]
    if len(set(connection_ids)) != len(connection_ids):
        raise ValueError("prepared network contains duplicate connection identities")
    if any(
        connection.start_node_id not in nodes or connection.end_node_id not in nodes
        for connection in network.connections
    ):
        raise ValueError("prepared network connection references an unknown node")

    boundary_pressures = exterior_boundary_pressures(network, wind_direction, config)
    areas = {connection.id: _effective_area(connection, config) for connection in network.connections}
    active = {connection.id: areas[connection.id] > 0 for connection in network.connections}
    coefficients: dict[str, float] = {}
    for connection in network.connections:
        if not active[connection.id]:
            continue
        if connection.is_virtual:
            coefficients[connection.id] = _passage_coefficient(connection, config, config.air_density_kg_m3)
        else:
            discharge = config.discharge_coefficient(connection.category)
            if not isfinite(discharge) or not 0 < discharge <= 1:
                raise ValueError(f"connection {connection.id} has invalid discharge coefficient")
            coefficient = discharge * areas[connection.id] * sqrt(2 / config.air_density_kg_m3)
            if not isfinite(coefficient) or coefficient <= 0:
                raise ValueError(f"connection {connection.id} has invalid flow coefficient")
            coefficients[connection.id] = coefficient

    component_list = _components(tuple(nodes), network.connections, active)
    pressures: dict[str, float | None] = {node_id: None for node_id in nodes}
    references: dict[str, PressureReferenceStatus] = {}
    residuals: dict[str, float | None] = {}
    failed_nodes: set[str] = set()
    failed_connections: set[str] = set()
    diagnostics: list[NumericalDiagnostic] = []
    total_iterations = 0

    for node_id, pressure in boundary_pressures.items():
        pressures[node_id] = pressure
        references[node_id] = PressureReferenceStatus.PRESCRIBED_EXTERIOR

    for component in component_list:
        internal_ids = tuple(node_id for node_id in component if nodes[node_id].kind is not NodeKind.EXTERIOR)
        if not internal_ids:
            continue
        component_connections = tuple(
            connection for connection in network.connections
            if active[connection.id]
            and connection.start_node_id in component
            and connection.end_node_id in component
        )
        exterior_ids = tuple(node_id for node_id in component if nodes[node_id].kind is NodeKind.EXTERIOR)
        if any(node_id not in boundary_pressures for node_id in exterior_ids):
            failed_nodes.update((*internal_ids, *exterior_ids))
            failed_connections.update(connection.id for connection in component_connections)
            diagnostics.append(NumericalDiagnostic(
                "missing_exterior_orientation",
                "An exterior boundary has no usable exposure direction.",
                component,
                tuple(connection.id for connection in component_connections),
            ))
            for node_id in (*internal_ids, *exterior_ids):
                references[node_id] = PressureReferenceStatus.NUMERICAL_FAILURE
            continue
        if not exterior_ids:
            for node_id in internal_ids:
                references[node_id] = PressureReferenceStatus.UNREFERENCED
                residuals[node_id] = 0.0
            diagnostics.append(NumericalDiagnostic(
                "pressure_unreferenced",
                "Component has no exterior pressure reference; its airflow is zero and absolute pressure is undetermined.",
                component,
                tuple(connection.id for connection in component_connections),
            ))
            continue

        values = [boundary_pressures[node_id] for node_id in exterior_ids]
        if config.reference_wind_speed_mps == 0:
            equilibrium_pressure = 0.0
            for node_id in internal_ids:
                pressures[node_id] = equilibrium_pressure
                references[node_id] = PressureReferenceStatus.EQUILIBRIUM
                residuals[node_id] = 0.0
            continue
        if max(values) - min(values) <= 1e-12:
            equilibrium_pressure = sum(values) / len(values)
            for node_id in internal_ids:
                pressures[node_id] = equilibrium_pressure
                references[node_id] = PressureReferenceStatus.EQUILIBRIUM
                residuals[node_id] = 0.0
            continue

        failure_message = "Pressure solver did not converge for this component."
        try:
            solved, iterations, component_residuals, failure_code = _solve_component(
                component, internal_ids, component_connections, boundary_pressures,
                coefficients, solver_config,
            )
        except (ValueError, FloatingPointError, OverflowError) as exc:
            solved, iterations, component_residuals, failure_code = None, 0, None, "invalid_system"
            failure_message = str(exc)
        total_iterations += iterations
        residuals.update(component_residuals or {})
        if solved is None:
            failed_nodes.update(internal_ids)
            failed_connections.update(connection.id for connection in component_connections)
            for node_id in internal_ids:
                references[node_id] = PressureReferenceStatus.NUMERICAL_FAILURE
            diagnostics.append(NumericalDiagnostic(
                failure_code or "solver_failed",
                failure_message,
                component,
                tuple(connection.id for connection in component_connections),
            ))
            continue
        for node_id, pressure in solved.items():
            pressures[node_id] = pressure
            references[node_id] = PressureReferenceStatus.SOLVED

    connection_results = []
    calculated_flows: dict[str, float | None] = {}
    for connection in network.connections:
        start_pressure = pressures[connection.start_node_id]
        end_pressure = pressures[connection.end_node_id]
        pressure_difference = (
            start_pressure - end_pressure
            if start_pressure is not None and end_pressure is not None
            else None
        )
        if not active[connection.id]:
            flow = 0.0
        elif connection.id in failed_connections:
            flow = None
        elif pressure_difference is not None:
            flow, _ = _flow_and_derivative(
                pressure_difference, coefficients[connection.id],
                solver_config.pressure_regularization_pa,
            )
        else:
            flow = 0.0
        calculated_flows[connection.id] = flow
        connection_results.append(ConnectionFlowResult(
            connection.id, connection.start_node_id, connection.end_node_id,
            areas[connection.id], pressure_difference, flow, active[connection.id],
        ))

    for node_id, node in nodes.items():
        if node.kind is NodeKind.EXTERIOR or node_id in failed_nodes:
            continue
        if references.get(node_id) is PressureReferenceStatus.UNREFERENCED:
            continue
        balance = 0.0
        for connection in network.connections:
            flow = calculated_flows[connection.id]
            if flow is None or not active[connection.id]:
                continue
            if connection.start_node_id == node_id:
                balance += flow
            elif connection.end_node_id == node_id:
                balance -= flow
        residuals[node_id] = balance

    node_results = tuple(
        NodePressureResult(
            node.id,
            node.room_id,
            pressures[node.id],
            references.get(node.id, PressureReferenceStatus.UNREFERENCED),
            residuals.get(node.id),
        )
        for node in network.nodes
    )
    valid_residuals = [abs(value) for value in residuals.values() if value is not None]
    maximum_residual = max(valid_residuals, default=0.0)
    any_unreferenced = any(
        result.pressure_reference is PressureReferenceStatus.UNREFERENCED
        for result in node_results
        if nodes[result.node_id].kind is not NodeKind.EXTERIOR
    )
    if failed_nodes:
        status = ScenarioStatus.FAILED
    elif config.reference_wind_speed_mps == 0:
        status = ScenarioStatus.ZERO_WIND
    elif any_unreferenced and all(
        result.pressure_reference is PressureReferenceStatus.UNREFERENCED
        for result in node_results
        if nodes[result.node_id].kind is not NodeKind.EXTERIOR
    ):
        status = ScenarioStatus.UNREFERENCED
    elif all(flow in (None, 0.0) or abs(flow) <= solver_config.absolute_airflow_tolerance_m3_s
             for flow in calculated_flows.values()):
        status = ScenarioStatus.ZERO_FLOW
    else:
        status = ScenarioStatus.CONVERGED
    return PressureNetworkSolution(
        wind_direction,
        config.reference_wind_speed_mps,
        config.scenario,
        status,
        total_iterations,
        maximum_residual,
        node_results,
        tuple(connection_results),
        tuple(diagnostics),
    )
