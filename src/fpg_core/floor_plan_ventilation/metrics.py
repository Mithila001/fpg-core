"""Physical air-renewal metrics and upstream source attribution."""

from __future__ import annotations

from collections import defaultdict, deque
from math import isfinite
from typing import cast

import numpy as np

from ..domain import RoomId, RoomType
from .config import PhysicalMetricsConfig
from .contracts import (
    AirflowConnection,
    DirectedAirflow,
    MetricAvailability,
    NodeKind,
    NodePhysicalMetrics,
    PhysicalMetricDiagnostic,
    PhysicalMetricsResult,
    PhysicalMetricsStatus,
    PreparedAirflowNetwork,
    PressureNetworkSolution,
    PressureReferenceStatus,
    RoomPhysicalMetrics,
    ScenarioStatus,
)

_SOURCE_TYPES = (
    RoomType.KITCHEN,
    RoomType.BATHROOM,
    RoomType.ATTACHED_BATHROOM,
    RoomType.GARAGE,
)


def _reachable_from_outdoors(
    nodes, airflows: tuple[DirectedAirflow, ...]
) -> set[str]:
    outgoing: dict[str, list[str]] = defaultdict(list)
    queue: deque[str] = deque()
    reached: set[str] = set()
    for flow in airflows:
        if nodes[flow.source_node_id].kind is NodeKind.EXTERIOR:
            if flow.target_node_id not in reached:
                reached.add(flow.target_node_id)
                queue.append(flow.target_node_id)
        else:
            outgoing[flow.source_node_id].append(flow.target_node_id)
    while queue:
        source = queue.popleft()
        for target in outgoing[source]:
            if target not in reached:
                reached.add(target)
                queue.append(target)
    return {node_id for node_id in reached if nodes[node_id].kind is not NodeKind.EXTERIOR}


def _undirected_components(node_ids: set[str], airflows: tuple[DirectedAirflow, ...]):
    adjacency: dict[str, set[str]] = {node_id: set() for node_id in node_ids}
    for flow in airflows:
        if flow.source_node_id in node_ids and flow.target_node_id in node_ids:
            adjacency[flow.source_node_id].add(flow.target_node_id)
            adjacency[flow.target_node_id].add(flow.source_node_id)
    unseen = set(node_ids)
    while unseen:
        seed = min(unseen)
        component = {seed}
        queue = deque([seed])
        unseen.remove(seed)
        while queue:
            current = queue.popleft()
            for neighbor in adjacency[current] & unseen:
                unseen.remove(neighbor)
                component.add(neighbor)
                queue.append(neighbor)
        yield tuple(sorted(component))


def _expand_failed_nodes(
    seeds: set[str],
    nodes,
    connections: tuple[AirflowConnection, ...],
    flow_by_id,
) -> set[str]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for connection in connections:
        flow = flow_by_id.get(connection.id)
        if flow is not None and flow.active:
            adjacency[connection.start_node_id].add(connection.end_node_id)
            adjacency[connection.end_node_id].add(connection.start_node_id)
    failed = {node_id for node_id in seeds if nodes[node_id].kind is not NodeKind.EXTERIOR}
    queue = deque(failed)
    while queue:
        current = queue.popleft()
        for neighbor in adjacency[current] - failed:
            if nodes[neighbor].kind is NodeKind.EXTERIOR:
                continue
            failed.add(neighbor)
            queue.append(neighbor)
    return {node_id for node_id in failed if node_id in nodes and nodes[node_id].kind is not NodeKind.EXTERIOR}


def _source_mixing(
    component: tuple[str, ...],
    nodes,
    airflows: tuple[DirectedAirflow, ...],
    outgoing: dict[str, float],
    config: PhysicalMetricsConfig,
) -> tuple[
    dict[str, tuple[tuple[RoomType, float | None], ...]],
    dict[str, tuple[tuple[RoomType, float | None], ...]],
]:
    component_set = set(component)
    incoming: dict[str, list[DirectedAirflow]] = defaultdict(list)
    for flow in airflows:
        if flow.target_node_id in component_set:
            incoming[flow.target_node_id].append(flow)
    by_category: dict[RoomType, dict[str, float]] = {}
    for category in _SOURCE_TYPES:
        sources = {
            node_id for node_id in component
            if nodes[node_id].room_type is category and outgoing[node_id] > config.stagnant_airflow_tolerance_m3_s
        }
        unknown = [node_id for node_id in component if node_id not in sources]
        unknown_index = {node_id: index for index, node_id in enumerate(unknown)}
        matrix: np.ndarray = np.zeros((len(unknown), len(unknown)), dtype=float)
        rhs: np.ndarray = np.zeros(len(unknown), dtype=float)
        for node_id, row in unknown_index.items():
            matrix[row, row] = sum(flow.airflow_m3_s for flow in incoming[node_id])
            for flow in incoming[node_id]:
                source = flow.source_node_id
                if nodes[source].kind is NodeKind.EXTERIOR:
                    continue
                if source in sources:
                    rhs[row] += flow.airflow_m3_s
                elif source in unknown_index:
                    matrix[row, unknown_index[source]] -= flow.airflow_m3_s
        values = {node_id: 1.0 for node_id in sources}
        if unknown:
            try:
                solution = np.linalg.solve(matrix, rhs)
            except np.linalg.LinAlgError as exc:
                raise ValueError(f"source mixing system is singular for {category.value}") from exc
            if not np.all(np.isfinite(solution)):
                raise ValueError(f"source mixing system is non-finite for {category.value}")
            values.update((node_id, float(value)) for node_id, value in zip(unknown, solution, strict=True))
        for node_id, value in values.items():
            if value < -1e-8 or value > 1 + 1e-8:
                raise ValueError(f"source fraction escaped [0, 1] for {category.value}")
            values[node_id] = min(1.0, max(0.0, value))
        by_category[category] = values

    incoming_fractions: dict[str, tuple[tuple[RoomType, float | None], ...]] = {}
    outgoing_fractions: dict[str, tuple[tuple[RoomType, float | None], ...]] = {}
    for node_id in component:
        node_inflow = sum(flow.airflow_m3_s for flow in incoming[node_id])
        if node_inflow <= config.stagnant_airflow_tolerance_m3_s:
            incoming_fractions[node_id] = tuple((category, None) for category in _SOURCE_TYPES)
            outgoing_fractions[node_id] = tuple((category, None) for category in _SOURCE_TYPES)
            continue
        upstream_values = []
        outgoing_values = []
        for category in _SOURCE_TYPES:
            attributed = sum(
                flow.airflow_m3_s * (
                    0.0 if nodes[flow.source_node_id].kind is NodeKind.EXTERIOR
                    else by_category[category].get(flow.source_node_id, 0.0)
                )
                for flow in incoming[node_id]
            ) / node_inflow
            attributed = min(1.0, max(0.0, attributed))
            upstream_values.append((category, attributed))
            outgoing_value = 1.0 if nodes[node_id].room_type is category else attributed
            outgoing_values.append((category, outgoing_value))
        incoming_fractions[node_id] = tuple(upstream_values)
        outgoing_fractions[node_id] = tuple(outgoing_values)
    return incoming_fractions, outgoing_fractions


def _weighted_fractions(
    contributions: list[tuple[float, tuple[tuple[RoomType, float | None], ...]]],
    total: float,
) -> tuple[tuple[RoomType, float | None], ...]:
    if total <= 0:
        return tuple((category, None) for category in _SOURCE_TYPES)
    result = []
    for category in _SOURCE_TYPES:
        value = sum(
            flow * dict(fractions).get(category, 0.0)
            for flow, fractions in contributions
        ) / total
        result.append((category, min(1.0, max(0.0, value))))
    return tuple(result)


def calculate_physical_metrics(
    network: PreparedAirflowNetwork,
    pressure_solution: PressureNetworkSolution,
    config: PhysicalMetricsConfig,
) -> PhysicalMetricsResult:
    """Calculate renewal metrics from one completed directional pressure solution."""
    if not isinstance(network, PreparedAirflowNetwork):
        raise TypeError("network must be a PreparedAirflowNetwork")
    if not isinstance(pressure_solution, PressureNetworkSolution):
        raise TypeError("pressure_solution must be a PressureNetworkSolution")
    if not isinstance(config, PhysicalMetricsConfig):
        raise TypeError("config must be a PhysicalMetricsConfig")

    nodes = network.node_by_id()
    if len(nodes) != len(network.nodes):
        raise ValueError("prepared network contains duplicate node identities")
    connections = {connection.id: connection for connection in network.connections}
    flows = {flow.connection_id: flow for flow in pressure_solution.connections}
    pressure_nodes = {node.node_id: node for node in pressure_solution.nodes}
    if len(connections) != len(network.connections) or len(flows) != len(pressure_solution.connections):
        raise ValueError("network or pressure solution contains duplicate identities")
    if set(connections) != set(flows):
        raise ValueError("pressure solution connections do not match the prepared network")
    if set(nodes) != set(pressure_nodes):
        raise ValueError("pressure solution nodes do not match the prepared network")
    for connection_id, connection in connections.items():
        result = flows[connection_id]
        if (result.start_node_id, result.end_node_id) != (
            connection.start_node_id, connection.end_node_id
        ):
            raise ValueError(f"pressure solution endpoints differ for {connection_id}")

    enclosed_ids = {
        node.id for node in network.nodes if node.kind is not NodeKind.EXTERIOR
    }
    diagnostics: list[PhysicalMetricDiagnostic] = []
    failed_seeds = {
        node_id for node_id, result in pressure_nodes.items()
        if result.pressure_reference is PressureReferenceStatus.NUMERICAL_FAILURE
    }
    for connection_id, flow in flows.items():
        if flow.airflow_m3_s is None or not isfinite(flow.airflow_m3_s):
            connection = connections[connection_id]
            failed_seeds.update((connection.start_node_id, connection.end_node_id))
        elif not flow.active and abs(flow.airflow_m3_s) > config.stagnant_airflow_tolerance_m3_s:
            connection = connections[connection_id]
            failed_seeds.update((connection.start_node_id, connection.end_node_id))
    for node_id in enclosed_ids:
        pressure_node = pressure_nodes[node_id]
        residual = pressure_node.conservation_residual_m3_s
        if residual is None and pressure_node.pressure_reference in (
            PressureReferenceStatus.SOLVED,
            PressureReferenceStatus.EQUILIBRIUM,
        ):
            failed_seeds.add(node_id)
            diagnostics.append(PhysicalMetricDiagnostic(
                "missing_airflow_conservation_residual",
                "Solved pressure node has no conservation residual.",
                nodes[node_id].room_id, (node_id,),
            ))
        if residual is not None and (
            not isfinite(residual) or abs(residual) > config.conservation_residual_tolerance_m3_s
        ):
            failed_seeds.add(node_id)
            diagnostics.append(PhysicalMetricDiagnostic(
                "significant_airflow_conservation_discrepancy",
                "Pressure-solver residual exceeds the physical metrics tolerance.",
                nodes[node_id].room_id, (node_id,),
            ))
    if pressure_solution.status is ScenarioStatus.FAILED and not failed_seeds:
        failed_seeds.update(enclosed_ids)
    failed_nodes = _expand_failed_nodes(failed_seeds, nodes, network.connections, flows)
    if failed_nodes:
        diagnostics.append(PhysicalMetricDiagnostic(
            "physical_metrics_unavailable",
            "Pressure or conservation failure makes metrics unavailable in this active component.",
            node_ids=tuple(sorted(failed_nodes)),
        ))

    directed = []
    for connection in network.connections:
        value = flows[connection.id].airflow_m3_s
        if value is None or not isfinite(value) or abs(value) <= config.stagnant_airflow_tolerance_m3_s:
            continue
        if value > 0:
            source, target, amount = connection.start_node_id, connection.end_node_id, value
        else:
            source, target, amount = connection.end_node_id, connection.start_node_id, -value
        if source in failed_nodes or target in failed_nodes:
            continue
        directed.append(DirectedAirflow(
            connection.id, source, target, amount, connection.opening_id,
            connection.is_virtual, nodes[source].kind is NodeKind.EXTERIOR,
        ))
    airflows = tuple(directed)

    stats = {
        node_id: {key: 0.0 for key in ("incoming", "outgoing", "outdoor", "enclosed", "exterior_out")}
        for node_id in enclosed_ids
    }
    for directed_flow in airflows:
        source_is_exterior = nodes[directed_flow.source_node_id].kind is NodeKind.EXTERIOR
        target_is_exterior = nodes[directed_flow.target_node_id].kind is NodeKind.EXTERIOR
        if directed_flow.target_node_id in enclosed_ids:
            target_metrics = stats[directed_flow.target_node_id]
            target_metrics["incoming"] += directed_flow.airflow_m3_s
            target_metrics["outdoor" if source_is_exterior else "enclosed"] += directed_flow.airflow_m3_s
        if directed_flow.source_node_id in enclosed_ids:
            source_metrics = stats[directed_flow.source_node_id]
            source_metrics["outgoing"] += directed_flow.airflow_m3_s
            if target_is_exterior:
                source_metrics["exterior_out"] += directed_flow.airflow_m3_s

    for node_id in enclosed_ids:
        volume = nodes[node_id].volume_m3
        if volume is None or not isfinite(volume) or volume <= 0:
            failed_nodes.add(node_id)
    if failed_nodes:
        failed_nodes = _expand_failed_nodes(failed_nodes, nodes, network.connections, flows)
        airflows = tuple(
            flow for flow in airflows
            if flow.source_node_id not in failed_nodes and flow.target_node_id not in failed_nodes
        )
        for node_id in failed_nodes:
            if node_id in stats:
                stats[node_id] = {key: 0.0 for key in stats[node_id]}
        stats = {
            node_id: {key: 0.0 for key in stats[node_id]}
            for node_id in stats
        }
        for directed_flow in airflows:
            source_is_exterior = nodes[directed_flow.source_node_id].kind is NodeKind.EXTERIOR
            target_is_exterior = nodes[directed_flow.target_node_id].kind is NodeKind.EXTERIOR
            if directed_flow.target_node_id in enclosed_ids:
                stats[directed_flow.target_node_id]["incoming"] += directed_flow.airflow_m3_s
                stats[directed_flow.target_node_id]["outdoor" if source_is_exterior else "enclosed"] += directed_flow.airflow_m3_s
            if directed_flow.source_node_id in enclosed_ids:
                stats[directed_flow.source_node_id]["outgoing"] += directed_flow.airflow_m3_s
                if target_is_exterior:
                    stats[directed_flow.source_node_id]["exterior_out"] += directed_flow.airflow_m3_s

    reachable = _reachable_from_outdoors(nodes, airflows) - failed_nodes
    ages: dict[str, float] = {}
    age_failed: set[str] = set()
    for component in _undirected_components(reachable, airflows):
        if any(stats[node_id]["outgoing"] <= config.stagnant_airflow_tolerance_m3_s for node_id in component):
            age_failed.update(component)
            diagnostics.append(PhysicalMetricDiagnostic(
                "air_age_system_invalid",
                "A node has outdoor-connected inflow but no sustained outgoing airflow.",
                node_ids=component,
            ))
            continue
        index = {node_id: i for i, node_id in enumerate(component)}
        matrix: np.ndarray = np.zeros((len(component), len(component)), dtype=float)
        rhs = np.asarray([nodes[node_id].volume_m3 for node_id in component], dtype=float)
        for node_id, row in index.items():
            matrix[row, row] = stats[node_id]["outgoing"]
        for directed_flow in airflows:
            if directed_flow.target_node_id in index and directed_flow.source_node_id in index:
                matrix[index[directed_flow.target_node_id], index[directed_flow.source_node_id]] -= directed_flow.airflow_m3_s
        try:
            age_values = np.linalg.solve(matrix, rhs)
            if not np.all(np.isfinite(age_values)) or np.any(age_values < -1e-9):
                raise np.linalg.LinAlgError("air age solution is invalid")
        except np.linalg.LinAlgError:
            age_failed.update(component)
            diagnostics.append(PhysicalMetricDiagnostic(
                "air_age_system_failed",
                "The air-age linear system was singular or returned invalid values.",
                node_ids=component,
            ))
            continue
        ages.update((node_id, max(0.0, float(value))) for node_id, value in zip(component, age_values, strict=True))

    incoming_sources: dict[str, tuple[tuple[RoomType, float | None], ...]] = {}
    outgoing_sources: dict[str, tuple[tuple[RoomType, float | None], ...]] = {}
    source_failed: set[str] = set()
    for component in _undirected_components(reachable, airflows):
        if set(component) & age_failed:
            source_failed.update(component)
            continue
        try:
            incoming, outgoing = _source_mixing(component, nodes, airflows, {
                node_id: stats[node_id]["outgoing"] for node_id in component
            }, config)
        except (ValueError, np.linalg.LinAlgError) as exc:
            source_failed.update(component)
            diagnostics.append(PhysicalMetricDiagnostic(
                "source_tracing_failed", str(exc), node_ids=component,
            ))
            continue
        incoming_sources.update(incoming)
        outgoing_sources.update(outgoing)

    node_metrics: list[NodePhysicalMetrics] = []
    for node in network.nodes:
        if node.kind is NodeKind.EXTERIOR:
            continue
        values = stats[node.id]
        if node.id in failed_nodes:
            node_metrics.append(NodePhysicalMetrics(
                node.id, node.room_id, node.room_type, node.volume_m3,
                None, None, None, None, None, None, None, None, None,
                tuple((category, None) for category in _SOURCE_TYPES),
                tuple((category, None) for category in _SOURCE_TYPES),
                MetricAvailability.FAILED, MetricAvailability.FAILED,
                MetricAvailability.FAILED,
            ))
            continue
        volume = cast(float, node.volume_m3)
        stagnant = node.id not in reachable
        age_status = (
            MetricAvailability.FAILED if node.id in age_failed
            else MetricAvailability.STAGNANT if stagnant
            else MetricAvailability.AVAILABLE
        )
        source_status = (
            MetricAvailability.FAILED if node.id in source_failed
            else MetricAvailability.STAGNANT if stagnant
            else MetricAvailability.AVAILABLE
        )
        age = ages.get(node.id)
        age_ach = 3600.0 / age if age is not None and age > 0 else (0.0 if age_status is MetricAvailability.STAGNANT else None)
        node_metrics.append(NodePhysicalMetrics(
            node.id, node.room_id, node.room_type, volume,
            values["incoming"], values["outgoing"], values["outdoor"],
            values["enclosed"], values["exterior_out"],
            3600.0 * values["incoming"] / volume,
            3600.0 * values["outdoor"] / volume,
            age, age_ach,
            incoming_sources.get(node.id, tuple((category, None) for category in _SOURCE_TYPES)),
            outgoing_sources.get(node.id, tuple((category, None) for category in _SOURCE_TYPES)),
            MetricAvailability.STAGNANT if stagnant else MetricAvailability.AVAILABLE,
            age_status,
            source_status,
        ))
        if stagnant and node.room_type is not RoomType.GARAGE:
            diagnostics.append(PhysicalMetricDiagnostic(
                "no_sustained_outdoor_renewal",
                "Node has no sustained directed airflow path from an outdoor boundary.",
                node.room_id, (node.id,),
            ))
            diagnostics.append(PhysicalMetricDiagnostic(
                "undefined_mean_air_age",
                "Mean air age is unbounded for a stagnant or disconnected node.",
                node.room_id, (node.id,),
            ))
            exterior_connections = [
                connection for connection in network.connections
                if not connection.is_virtual
                and flows[connection.id].active
                and node.id in (connection.start_node_id, connection.end_node_id)
                and nodes[connection.end_node_id if connection.start_node_id == node.id
                          else connection.start_node_id].kind is NodeKind.EXTERIOR
            ]
            if len(exterior_connections) == 1:
                diagnostics.append(PhysicalMetricDiagnostic(
                    "single_sided_exchange_not_modeled",
                    "Turbulence-driven bidirectional exchange through a single opening is not represented.",
                    node.room_id, (node.id,), (exterior_connections[0].id,),
                ))

    connection_by_id = connections
    room_groups: dict[RoomId, list[NodePhysicalMetrics]] = defaultdict(list)
    for metric in node_metrics:
        if metric.room_type is not RoomType.GARAGE:
            room_groups[metric.room_id].append(metric)
    node_metric_by_id = {metric.node_id: metric for metric in node_metrics}

    def internal_hallway_passage(flow: DirectedAirflow, room_id: RoomId) -> bool:
        connection = connection_by_id[flow.connection_id]
        return (
            connection.is_virtual
            and nodes[flow.source_node_id].room_id == room_id
            and nodes[flow.target_node_id].room_id == room_id
        )

    room_metrics: list[RoomPhysicalMetrics] = []
    for room_id, members in room_groups.items():
        member_ids = {member.node_id for member in members}
        room_type = members[0].room_type
        valid_volumes = [member.volume_m3 for member in members if member.volume_m3 is not None]
        volume = sum(valid_volumes) if len(valid_volumes) == len(members) else None
        boundary_in = [
            flow for flow in airflows
            if flow.target_node_id in member_ids and not internal_hallway_passage(flow, room_id)
        ]
        boundary_out = [
            flow for flow in airflows
            if flow.source_node_id in member_ids and not internal_hallway_passage(flow, room_id)
        ]
        flow_failed = any(member.metric_status is MetricAvailability.FAILED for member in members)
        if flow_failed or volume is None or volume <= 0:
            in_total = out_total = outdoor_in = enclosed_in = exterior_out = None
            total_ach = direct_ach = None
            metric_status = MetricAvailability.FAILED
        else:
            in_total = sum(flow.airflow_m3_s for flow in boundary_in)
            out_total = sum(flow.airflow_m3_s for flow in boundary_out)
            outdoor_in = sum(
                flow.airflow_m3_s for flow in boundary_in
                if nodes[flow.source_node_id].kind is NodeKind.EXTERIOR
            )
            enclosed_in = in_total - outdoor_in
            exterior_out = sum(
                flow.airflow_m3_s for flow in boundary_out
                if nodes[flow.target_node_id].kind is NodeKind.EXTERIOR
            )
            total_ach = 3600.0 * in_total / volume
            direct_ach = 3600.0 * outdoor_in / volume
            metric_status = (
                MetricAvailability.STAGNANT
                if all(member.metric_status is MetricAvailability.STAGNANT for member in members)
                else MetricAvailability.AVAILABLE
            )

        if any(member.air_age_status is MetricAvailability.FAILED for member in members):
            mean_age = age_ach = None
            age_status = MetricAvailability.FAILED
        elif any(member.air_age_status is MetricAvailability.STAGNANT for member in members):
            mean_age, age_ach = None, 0.0
            age_status = MetricAvailability.STAGNANT
        else:
            mean_age = sum(
                cast(float, member.mean_air_age_s) * cast(float, member.volume_m3)
                for member in members
            ) / cast(float, volume)
            age_ach = 3600.0 / mean_age if mean_age > 0 else None
            age_status = MetricAvailability.AVAILABLE if age_ach is not None else MetricAvailability.FAILED

        incoming_contributions: list[
            tuple[float, tuple[tuple[RoomType, float | None], ...]]
        ] = []
        for directed_flow in boundary_in:
            fractions: tuple[tuple[RoomType, float | None], ...]
            if nodes[directed_flow.source_node_id].kind is NodeKind.EXTERIOR:
                fractions = tuple((category, 0.0) for category in _SOURCE_TYPES)
            else:
                fractions = node_metric_by_id[directed_flow.source_node_id].outgoing_source_fractions
            incoming_contributions.append((directed_flow.airflow_m3_s, fractions))
        outgoing_contributions: list[
            tuple[float, tuple[tuple[RoomType, float | None], ...]]
        ] = [
            (directed_flow.airflow_m3_s, node_metric_by_id[directed_flow.source_node_id].outgoing_source_fractions)
            for directed_flow in boundary_out
        ]
        source_failed_member = any(member.source_status is MetricAvailability.FAILED for member in members)
        incoming_fraction: tuple[tuple[RoomType, float | None], ...]
        outgoing_fraction: tuple[tuple[RoomType, float | None], ...]
        if flow_failed or source_failed_member:
            incoming_fraction = outgoing_fraction = tuple((category, None) for category in _SOURCE_TYPES)
            source_status = MetricAvailability.FAILED
        elif in_total is None or out_total is None:
            incoming_fraction = outgoing_fraction = tuple((category, None) for category in _SOURCE_TYPES)
            source_status = MetricAvailability.FAILED
        else:
            incoming_fraction = _weighted_fractions(incoming_contributions, in_total)
            outgoing_fraction = _weighted_fractions(outgoing_contributions, out_total)
            source_status = (
                MetricAvailability.STAGNANT
                if in_total <= 0 and out_total <= 0
                else MetricAvailability.AVAILABLE
            )
        room_metrics.append(RoomPhysicalMetrics(
            room_id, room_type,
            tuple(member.node_id for member in members) if room_type is RoomType.HALLWAY else (),
            volume, in_total, out_total, outdoor_in, enclosed_in, exterior_out,
            total_ach, direct_ach, mean_age, age_ach,
            incoming_fraction, outgoing_fraction,
            metric_status, age_status, source_status,
        ))

    failed_metric_nodes = {
        metric.node_id for metric in node_metrics
        if metric.metric_status is MetricAvailability.FAILED
        or metric.air_age_status is MetricAvailability.FAILED
        or metric.source_status is MetricAvailability.FAILED
    }
    status = (
        PhysicalMetricsStatus.COMPLETE if not failed_metric_nodes or not node_metrics
        else PhysicalMetricsStatus.FAILED if len(failed_metric_nodes) == len(node_metrics)
        else PhysicalMetricsStatus.PARTIAL
    )
    return PhysicalMetricsResult(
        pressure_solution, pressure_solution.diagnostics, status, airflows, tuple(node_metrics),
        tuple(room_metrics), tuple(diagnostics),
    )
