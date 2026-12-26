"""Sequential eight-direction natural ventilation analysis."""

from __future__ import annotations

from dataclasses import replace
from math import isfinite
from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution, FloorPlan, RoomId, RoomType
from ..geometry_analysis import WallAnalysisConfig
from .api import prepare_airflow_network
from .config import (
    PhysicalMetricsConfig,
    PressureSolverConfig,
    VentilationConfig,
    WindDirection,
)
from .contracts import (
    AggregatedHallwaySectionMetrics,
    AggregatedRoomPhysicalMetrics,
    AggregateMetricStatus,
    AggregateMetricSummary,
    AnalysisDiagnostic,
    AnalysisStatus,
    DirectionalNodeMetrics,
    DirectionalRoomMetrics,
    DirectionalVentilationResult,
    DirectionAnalysisStatus,
    MetricAvailability,
    NaturalVentilationAnalysis,
    NodeKind,
    PhysicalMetricsStatus,
    PreparedAirflowNetwork,
    ScenarioStatus,
    SourceAttributionSummary,
)
from .exceptions import VentilationConfigurationError, VentilationInputError
from .metrics import calculate_physical_metrics
from .solver import solve_airflow_network

_ROOM_METRICS = (
    "incoming_airflow_m3_s",
    "outgoing_airflow_m3_s",
    "direct_outdoor_inflow_m3_s",
    "total_ach",
    "direct_outdoor_ach",
    "age_based_ach",
    "mean_air_age_s",
)
_SOURCE_TYPES = (
    RoomType.KITCHEN,
    RoomType.BATHROOM,
    RoomType.ATTACHED_BATHROOM,
    RoomType.GARAGE,
)


def _summary(
    values: tuple[tuple[WindDirection, float, float | None, bool], ...],
) -> AggregateMetricSummary:
    finite_values = tuple((direction, value) for direction, _, value, _ in values if value is not None)
    min_direction, minimum = min(finite_values, key=lambda item: item[1]) if finite_values else (None, None)
    max_direction, maximum = max(finite_values, key=lambda item: item[1]) if finite_values else (None, None)
    unbounded_directions = tuple(direction for direction, _, _, unbounded in values if unbounded)
    weighted_unbounded = any(
        unbounded and weight > 0 for _, weight, _, unbounded in values
    )
    weighted_complete = all(
        value is not None or unbounded or weight == 0
        for _, weight, value, unbounded in values
    )
    weighted_mean = None
    if weighted_complete and not weighted_unbounded:
        weighted_mean = sum(
            weight * value
            for _, weight, value, _ in values
            if value is not None
        )
    complete = len(finite_values) + len(unbounded_directions) == len(values)
    if complete:
        status = AggregateMetricStatus.COMPLETE
    elif finite_values or unbounded_directions:
        status = AggregateMetricStatus.PARTIAL
    else:
        status = AggregateMetricStatus.UNAVAILABLE
    return AggregateMetricSummary(
        weighted_mean=weighted_mean,
        minimum=minimum,
        maximum=None if unbounded_directions else maximum,
        minimum_direction=min_direction,
        maximum_direction=(unbounded_directions[0] if unbounded_directions else max_direction),
        coverage_weight=sum(
            weight for _, weight, value, unbounded in values
            if value is not None or unbounded
        ),
        status=status,
        weighted_mean_unbounded=weighted_unbounded,
        maximum_unbounded=bool(unbounded_directions),
    )


def _room_aggregates(
    network: PreparedAirflowNetwork,
    directions: tuple[DirectionalVentilationResult, ...],
) -> tuple[AggregatedRoomPhysicalMetrics, ...]:
    room_nodes: dict[RoomId, list] = {}
    for node in network.nodes:
        if (node.room_id is not None and node.kind is not NodeKind.EXTERIOR
                and node.room_type is not RoomType.GARAGE):
            room_nodes.setdefault(node.room_id, []).append(node)

    results = []
    for room_id, nodes in room_nodes.items():
        room_type = nodes[0].room_type
        directional: list[DirectionalRoomMetrics] = []
        for direction in directions:
            metrics = None
            if direction.physical_metrics is not None:
                metrics = next(
                    (room for room in direction.physical_metrics.rooms if room.room_id == room_id),
                    None,
                )
            directional.append(DirectionalRoomMetrics(direction.wind_direction, direction.weight, metrics))
        direction_tuple = tuple(directional)
        summaries = []
        for metric_name in _ROOM_METRICS:
            values: list[tuple[WindDirection, float, float | None, bool]] = []
            for item in direction_tuple:
                value = getattr(item.metrics, metric_name) if item.metrics is not None else None
                unbounded = (metric_name == "mean_air_age_s" and item.metrics is not None
                             and item.metrics.air_age_status is MetricAvailability.STAGNANT)
                if value is not None and not isfinite(value):
                    value = None
                values.append((item.wind_direction, item.weight, value, unbounded))
            summaries.append((metric_name, _summary(tuple(values))))

        source_summaries = []
        for source_type in _SOURCE_TYPES:
            source_values: list[tuple[WindDirection, float, float | None]] = []
            for item in direction_tuple:
                fraction = None
                if item.metrics is not None:
                    fraction = dict(item.metrics.incoming_source_fractions).get(source_type)
                if fraction is not None and not isfinite(fraction):
                    fraction = None
                source_values.append((item.wind_direction, item.weight, fraction))
            defined = tuple((direction, weight, value) for direction, weight, value in source_values if value is not None)
            coverage = sum(weight for _, weight, _ in defined)
            weighted_mean = (
                sum(weight * value for _, weight, value in defined) / coverage
                if coverage > 0 else None
            )
            maximum_direction, maximum = (
                max(((direction, value) for direction, _, value in defined), key=lambda item: item[1])
                if defined else (None, None)
            )
            source_summaries.append(SourceAttributionSummary(
                source_type=source_type,
                conditional_weighted_mean_fraction=weighted_mean,
                maximum_fraction=maximum,
                maximum_direction=maximum_direction,
                coverage_weight=coverage,
                status=(AggregateMetricStatus.COMPLETE if len(defined) == len(directions)
                        else AggregateMetricStatus.PARTIAL if defined
                        else AggregateMetricStatus.UNAVAILABLE),
            ))

        stagnant = tuple(
            item.wind_direction for item in direction_tuple
            if item.metrics is not None and item.metrics.air_age_status is MetricAvailability.STAGNANT
        )
        failed = tuple(
            item.wind_direction for item in direction_tuple
            if item.metrics is None or MetricAvailability.FAILED in (
                item.metrics.metric_status, item.metrics.air_age_status, item.metrics.source_status
            )
        )
        valid_metrics_count = len(direction_tuple) - len(failed)
        metric_status = (AggregateMetricStatus.COMPLETE if valid_metrics_count == len(direction_tuple)
                         else AggregateMetricStatus.PARTIAL if valid_metrics_count
                         else AggregateMetricStatus.UNAVAILABLE)
        results.append(AggregatedRoomPhysicalMetrics(
            room_id=room_id,
            room_type=room_type,
            section_node_ids=tuple(node.id for node in nodes),
            section_geometries=tuple((node.id, node.geometry) for node in nodes),
            directional_metrics=direction_tuple,
            metric_summaries=tuple(summaries),
            source_attribution=tuple(source_summaries),
            stagnant_directions=stagnant,
            failed_directions=failed,
            status=metric_status,
        ))
    return tuple(results)


def _hallway_section_aggregates(
    network: PreparedAirflowNetwork,
    directions: tuple[DirectionalVentilationResult, ...],
) -> tuple[AggregatedHallwaySectionMetrics, ...]:
    results = []
    for node in network.nodes:
        if node.kind is not NodeKind.HALLWAY_SECTION:
            continue
        directional = []
        for direction in directions:
            metrics = None
            if direction.physical_metrics is not None:
                metrics = next(
                    (item for item in direction.physical_metrics.nodes if item.node_id == node.id),
                    None,
                )
            directional.append(DirectionalNodeMetrics(
                direction.wind_direction, direction.weight, metrics
            ))
        direction_tuple = tuple(directional)
        summaries = []
        for metric_name in _ROOM_METRICS:
            values = []
            for item in direction_tuple:
                value = getattr(item.metrics, metric_name) if item.metrics is not None else None
                unbounded = (metric_name == "mean_air_age_s" and item.metrics is not None
                             and item.metrics.air_age_status is MetricAvailability.STAGNANT)
                if value is not None and not isfinite(value):
                    value = None
                values.append((item.wind_direction, item.weight, value, unbounded))
            summaries.append((metric_name, _summary(tuple(values))))
        sources = []
        for source_type in _SOURCE_TYPES:
            defined = []
            for item in direction_tuple:
                fraction = (
                    dict(item.metrics.incoming_source_fractions).get(source_type)
                    if item.metrics is not None else None
                )
                if fraction is not None and isfinite(fraction):
                    defined.append((item.wind_direction, item.weight, fraction))
            coverage = sum(weight for _, weight, _ in defined)
            sources.append(SourceAttributionSummary(
                source_type,
                sum(weight * value for _, weight, value in defined) / coverage if coverage > 0 else None,
                max(((value, direction) for direction, _, value in defined), default=(None, None))[0],
                max(((value, direction) for direction, _, value in defined), default=(None, None))[1],
                coverage,
                (AggregateMetricStatus.COMPLETE if len(defined) == len(direction_tuple)
                 else AggregateMetricStatus.PARTIAL if defined
                 else AggregateMetricStatus.UNAVAILABLE),
            ))
        stagnant = tuple(
            item.wind_direction for item in direction_tuple
            if item.metrics is not None and item.metrics.air_age_status is MetricAvailability.STAGNANT
        )
        failed = tuple(
            item.wind_direction for item in direction_tuple
            if item.metrics is None or MetricAvailability.FAILED in (
                item.metrics.metric_status, item.metrics.air_age_status, item.metrics.source_status
            )
        )
        valid_count = len(direction_tuple) - len(failed)
        status = (AggregateMetricStatus.COMPLETE if valid_count == len(direction_tuple)
                  else AggregateMetricStatus.PARTIAL if valid_count
                  else AggregateMetricStatus.UNAVAILABLE)
        results.append(AggregatedHallwaySectionMetrics(
            node.id, node.room_id, node.room_type, node.geometry, direction_tuple,
            tuple(summaries), tuple(sources), stagnant, failed, status,
        ))
    return tuple(results)


def analyze_prepared_airflow_network(
    network: PreparedAirflowNetwork,
    config: VentilationConfig,
    solver_config: PressureSolverConfig,
    metrics_config: PhysicalMetricsConfig,
    *,
    include_details: bool = False,
) -> FeatureExecution[NaturalVentilationAnalysis, None]:
    """Analyze one reusable prepared network in all eight wind directions."""
    started = perf_counter()
    if not isinstance(network, PreparedAirflowNetwork):
        raise VentilationInputError("network must be a PreparedAirflowNetwork")
    effective_config = config
    effective_solver_config = solver_config
    if not isinstance(metrics_config, PhysicalMetricsConfig):
        raise VentilationConfigurationError("metrics_config must be a PhysicalMetricsConfig")
    if not isinstance(include_details, bool):
        raise VentilationInputError("include_details must be a boolean")
    if not isinstance(effective_config, VentilationConfig):
        raise VentilationConfigurationError("config must be a VentilationConfig")
    if not isinstance(effective_solver_config, PressureSolverConfig):
        raise VentilationConfigurationError("solver_config must be a PressureSolverConfig")

    weights = dict(effective_config.wind_direction_weights)
    directional_results = []
    diagnostics = []
    directional_started = perf_counter()
    for direction in WindDirection:
        direction_started = perf_counter()
        pressure = solve_airflow_network(network, direction, effective_config, effective_solver_config)
        physical = calculate_physical_metrics(network, pressure, metrics_config)
        is_complete = (
            pressure.status is not ScenarioStatus.FAILED
            and physical.status is PhysicalMetricsStatus.COMPLETE
        )
        direction_diagnostics = tuple(
            [item.message for item in pressure.diagnostics]
            + [item.message for item in physical.diagnostics]
        )
        result = DirectionalVentilationResult(
            wind_direction=direction,
            weight=weights[direction],
            pressure_solution=pressure,
            physical_metrics=physical,
            status=(DirectionAnalysisStatus.COMPLETE if is_complete else DirectionAnalysisStatus.FAILED),
            duration_s=perf_counter() - direction_started,
            diagnostics=direction_diagnostics,
        )
        directional_results.append(result)
        if not is_complete:
            diagnostics.append(AnalysisDiagnostic(
                "direction_incomplete",
                f"{direction.value} analysis has unavailable pressure or physical metrics.",
                direction,
            ))
        for item in physical.diagnostics:
            diagnostics.append(AnalysisDiagnostic(
                item.code, item.message, direction, item.room_id, item.node_ids, item.connection_ids
            ))

    direction_tuple = tuple(directional_results)
    rooms = _room_aggregates(network, direction_tuple)
    hallway_sections = _hallway_section_aggregates(network, direction_tuple)
    valid_count = sum(item.status is DirectionAnalysisStatus.COMPLETE for item in direction_tuple)
    status = (
        AnalysisStatus.COMPLETE if valid_count == len(WindDirection)
        else AnalysisStatus.INCOMPLETE if valid_count else AnalysisStatus.FAILED
    )
    for room in rooms:
        if len(room.stagnant_directions) == len(WindDirection):
            diagnostics.append(AnalysisDiagnostic(
                "room_consistently_stagnant",
                "Room has no sustained outdoor renewal in any standard wind direction.",
                room_id=room.room_id,
                node_ids=room.section_node_ids,
            ))
        for direction in room.stagnant_directions:
            diagnostics.append(AnalysisDiagnostic(
                "room_stagnant_direction",
                "Room has no sustained outdoor renewal in this direction.",
                direction,
                room.room_id,
                room.section_node_ids,
            ))
    analysis_result = NaturalVentilationAnalysis(
        status=status,
        scenario=effective_config.scenario,
        ventilation_config=effective_config,
        solver_config=effective_solver_config,
        prepared_network=network,
        directional_weights=tuple((direction, weights[direction]) for direction in WindDirection),
        directions=direction_tuple,
        rooms=rooms,
        hallway_sections=hallway_sections,
        diagnostics=tuple(diagnostics),
        preparation_duration_s=0.0,
        directional_analysis_duration_s=perf_counter() - directional_started,
        total_duration_s=perf_counter() - started,
    )
    return FeatureExecution(
        result=analysis_result,
        details=None,
        metadata=ExecutionMetadata(include_details, perf_counter() - started),
    )


def analyze_natural_ventilation(
    floor_plan: FloorPlan,
    config: VentilationConfig,
    solver_config: PressureSolverConfig,
    metrics_config: PhysicalMetricsConfig,
    wall_analysis_config: WallAnalysisConfig,
    *,
    include_details: bool = False,
) -> FeatureExecution[NaturalVentilationAnalysis, None]:
    """Prepare a finalized floor plan once and analyze eight wind directions."""
    started = perf_counter()
    effective_config = config
    effective_solver_config = solver_config
    if not isinstance(effective_config, VentilationConfig):
        raise VentilationConfigurationError("config must be a VentilationConfig")
    if not isinstance(effective_solver_config, PressureSolverConfig):
        raise VentilationConfigurationError("solver_config must be a PressureSolverConfig")
    if not isinstance(metrics_config, PhysicalMetricsConfig):
        raise VentilationConfigurationError("metrics_config must be a PhysicalMetricsConfig")
    if not isinstance(wall_analysis_config, WallAnalysisConfig):
        raise VentilationConfigurationError("wall_analysis_config must be a WallAnalysisConfig")
    if not isinstance(include_details, bool):
        raise VentilationInputError("include_details must be a boolean")
    preparation_started = perf_counter()
    network_execution = prepare_airflow_network(
        floor_plan, effective_config, wall_analysis_config
    )
    preparation_duration = perf_counter() - preparation_started
    analysis_execution = analyze_prepared_airflow_network(
        network_execution.result, effective_config, effective_solver_config, metrics_config,
        include_details=include_details,
    )
    result = replace(
        analysis_execution.result,
        preparation_duration_s=preparation_duration,
        total_duration_s=perf_counter() - started,
    )
    return FeatureExecution(
        result=result,
        details=None,
        metadata=ExecutionMetadata(include_details, perf_counter() - started),
    )
