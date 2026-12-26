from dataclasses import replace
from math import isclose

import fpg_core.floor_plan_ventilation.analysis as ventilation_analysis
import pytest
from fpg_core.domain import (
    FloorPlan,
    FloorPlanOpening,
    FloorPlanRoom,
    OpeningId,
    OpeningPurpose,
    OpeningType,
    Point,
    Polygon,
    RoomId,
    RoomType,
)
from fpg_core.geometry_analysis import WallAnalysisConfig
from fpg_core.floor_plan_ventilation import (
    AggregateMetricStatus,
    AirflowConnection,
    AirflowNode,
    AnalysisStatus,
    ConnectionFlowResult,
    MetricAvailability,
    NodeKind,
    NodePressureResult,
    OpeningCategory,
    PhysicalMetricsConfig,
    PhysicalMetricsStatus,
    PreparedAirflowNetwork,
    PressureNetworkSolution,
    PressureReferenceStatus,
    PressureSolverConfig,
    ScenarioStatus,
    VentilationConfig,
    VentilationScenario,
    WindDirection,
    analyze_natural_ventilation,
    calculate_physical_metrics,
    exterior_boundary_pressures,
    prepare_airflow_network,
    solve_airflow_network,
)



def _prepare_network(plan, config=None):
    config = VentilationConfig() if config is None else config
    return prepare_airflow_network(plan, config, WallAnalysisConfig()).result


def _solve_network(network, direction, config=None, solver_config=None):
    config = VentilationConfig() if config is None else config
    solver_config = PressureSolverConfig() if solver_config is None else solver_config
    return solve_airflow_network(network, direction, config, solver_config)


def _physical_metrics(network, pressure, config=None):
    config = PhysicalMetricsConfig() if config is None else config
    return calculate_physical_metrics(network, pressure, config)


def _analyze_network(plan, config=None, solver_config=None):
    config = VentilationConfig() if config is None else config
    solver_config = PressureSolverConfig() if solver_config is None else solver_config
    return analyze_natural_ventilation(
        plan, config, solver_config, PhysicalMetricsConfig(), WallAnalysisConfig()
    ).result

def rectangle(x1, y1, x2, y2):
    return Polygon((Point(x1, y1), Point(x2, y1), Point(x2, y2), Point(x1, y2)))


def test_prepared_network_keeps_openings_and_segments_complex_hallway():
    living = FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 20, 20))
    hallway = FloorPlanRoom(
        RoomId("hall"), RoomType.HALLWAY, "Hall",
        Polygon((Point(20, 0), Point(30, 0), Point(30, 20), Point(40, 20), Point(40, 30), Point(20, 30))),
    )
    veranda = FloorPlanRoom(RoomId("veranda"), RoomType.VERANDA, "Veranda", rectangle(0, -10, 20, 0))
    garage = FloorPlanRoom(RoomId("garage"), RoomType.GARAGE, "Garage", rectangle(50, 0, 70, 20))
    plan = FloorPlan(
        rectangle(-10, -10, 80, 40), [living, hallway, veranda, garage],
        [
            FloorPlanOpening(OpeningId("internal"), OpeningType.DOOR, OpeningPurpose.ROOM_CONNECTION,
                             Point(20, 4), Point(20, 12), (living.id, hallway.id)),
            FloorPlanOpening(OpeningId("veranda-door"), OpeningType.DOOR, OpeningPurpose.ROOM_CONNECTION,
                             Point(5, 0), Point(15, 0), (living.id, veranda.id)),
            FloorPlanOpening(OpeningId("window"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
                             Point(5, 20), Point(15, 20), (living.id,)),
        ],
    )

    network = _prepare_network(plan)
    hallway_nodes = [node for node in network.nodes if node.room_id == hallway.id]
    assert len(hallway_nodes) == 2
    assert all(node.kind is NodeKind.HALLWAY_SECTION and node.volume_m3 > 0 for node in hallway_nodes)
    assert sum(node.area_m2 for node in hallway_nodes) == 4.0
    living_node = next(node for node in network.nodes if node.room_id == living.id)
    assert living_node.area_m2 == 4.0 and living_node.volume_m3 == 11.2
    assert sum(connection.is_virtual for connection in network.connections) == 1
    internal_connection = next(c for c in network.connections if c.opening_id == "internal")
    assert internal_connection.start_node_id in {node.id for node in hallway_nodes} or (
        internal_connection.end_node_id in {node.id for node in hallway_nodes}
    )
    veranda_node = next(node for node in network.nodes if node.room_id == veranda.id)
    assert veranda_node.kind is NodeKind.EXTERIOR
    assert veranda_node.exposure_directions
    garage_connection = next(c for c in network.connections if c.is_synthetic)
    assert garage_connection.category is OpeningCategory.OPEN_GARAGE_ENTRANCE
    assert isclose(garage_connection.width_m, 2.0)
    assert isclose(garage_connection.height_m, 2.4)
    assert isclose(garage_connection.physical_area_m2, 4.8)
    assert garage_connection.effective_area_m2 == garage_connection.physical_area_m2
    assert garage_connection.orientation is WindDirection.FRONT
    assert next(c for c in network.connections if c.opening_id == "window").width_m == 1.0


def test_normal_use_and_open_house_availability_are_distinct():
    normal = VentilationConfig()
    open_house = VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE)
    assert normal.availability_factor(OpeningCategory.MAIN_ENTRANCE) == 0
    assert open_house.availability_factor(OpeningCategory.MAIN_ENTRANCE) == 1


def test_long_straight_hallway_subdivision_is_opt_in():
    hall = FloorPlanRoom(RoomId("long-hall"), RoomType.HALLWAY, "Hall", rectangle(0, 0, 40, 10))
    plan = FloorPlan(hall.boundary, [hall])
    network = _prepare_network(
        plan, VentilationConfig(max_straight_hallway_section_length_m=1.0)
    )
    assert len(network.nodes) == 4
    assert len([connection for connection in network.connections if connection.is_virtual]) == 3
    assert sum(connection.passage_length_m for connection in network.connections if connection.is_virtual) == 4.0
    assert sum(node.area_m2 for node in network.nodes) == 4.0


def pressure_test_network(
    interior_count=1, front=WindDirection.FRONT, back=WindDirection.BACK, room_types=None
):
    rooms = [
        AirflowNode(f"room:{index}", NodeKind.ROOM, RoomId(f"r{index}"),
                    room_types[index] if room_types else RoomType.LIVING_ROOM, None, 10.0, 4.0)
        for index in range(interior_count)
    ]
    nodes = [
        AirflowNode("outside:front", NodeKind.EXTERIOR, None, None, None, None, None),
        *rooms,
        AirflowNode("outside:back", NodeKind.EXTERIOR, None, None, None, None, None),
    ]
    connections = [
        AirflowConnection("front", "outside:front", "room:0", OpeningCategory.GENERAL_WINDOW,
                          "front-window", 1.0, 1.0, 1.0, 1.0, 1.0, 0.6, None, 0, front, None),
    ]
    for index in range(interior_count - 1):
        connections.append(AirflowConnection(
            f"door:{index}", f"room:{index}", f"room:{index + 1}",
            OpeningCategory.INTERNAL_DOOR, f"door:{index}", 1.0, 2.0,
            2.0, 1.0, 2.0, 0.65, None, 0, None, None,
        ))
    connections.append(AirflowConnection(
        "back", f"room:{interior_count - 1}", "outside:back",
        OpeningCategory.GENERAL_WINDOW, "back-window", 1.0, 1.0,
        1.0, 1.0, 1.0, 0.6, None, 0, back, None,
    ))
    return PreparedAirflowNetwork(tuple(nodes), tuple(connections), (), 10)


def test_equal_openings_cross_ventilate_at_midpoint_pressure():
    config = VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE)
    prepared = pressure_test_network()
    boundary_pressures = exterior_boundary_pressures(prepared, WindDirection.FRONT, config)
    assert isclose(boundary_pressures["outside:front"], 1.44)
    assert isclose(boundary_pressures["outside:back"], -0.72)
    result = _solve_network(
        prepared, WindDirection.FRONT, config
    )
    node = next(item for item in result.nodes if item.node_id == "room:0")
    assert result.status is ScenarioStatus.CONVERGED
    assert isclose(node.pressure_pa, 0.36, abs_tol=1e-8)
    incoming, outgoing = result.connections
    assert incoming.airflow_m3_s > 0 and outgoing.airflow_m3_s > 0
    assert isclose(incoming.airflow_m3_s, outgoing.airflow_m3_s, abs_tol=1e-8)
    assert result.maximum_conservation_residual_m3_s < 1e-8
    metrics = _physical_metrics(prepared, result)
    room_metrics = next(metric for metric in metrics.nodes if metric.node_id == "room:0")
    airflow = result.connections[0].airflow_m3_s
    assert isclose(room_metrics.incoming_airflow_m3_s, airflow)
    assert isclose(room_metrics.outgoing_airflow_m3_s, airflow)
    assert isclose(room_metrics.total_ach, 3600 * airflow / 10)
    assert isclose(room_metrics.direct_outdoor_ach, room_metrics.total_ach)
    assert isclose(room_metrics.mean_air_age_s, 10 / airflow)
    assert isclose(room_metrics.age_based_ach, 3600 * airflow / 10)


def test_two_room_air_age_includes_upstream_volume_and_no_direct_downstream_supply():
    prepared = pressure_test_network(2)
    pressure = _solve_network(
        prepared, WindDirection.FRONT,
        VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE),
    )
    metrics = _physical_metrics(prepared, pressure)
    upstream, downstream = (metric for metric in metrics.nodes)
    door_flow = next(flow.airflow_m3_s for flow in pressure.connections if flow.connection_id == "door:0")
    assert downstream.direct_outdoor_inflow_m3_s == 0
    assert downstream.direct_outdoor_ach == 0
    assert isclose(upstream.mean_air_age_s, 10 / door_flow, rel_tol=1e-5)
    expected_downstream_age = (
        downstream.volume_m3 + door_flow * upstream.mean_air_age_s
    ) / downstream.outgoing_airflow_m3_s
    assert isclose(downstream.mean_air_age_s, expected_downstream_age, rel_tol=1e-8)
    assert downstream.age_based_ach < upstream.age_based_ach


def test_equal_pressure_zero_wind_closed_and_unreferenced_components():
    open_house = VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE)
    equal = _solve_network(
        pressure_test_network(front=WindDirection.FRONT, back=WindDirection.FRONT),
        WindDirection.FRONT, open_house,
    )
    assert equal.status is ScenarioStatus.ZERO_FLOW
    assert all(connection.airflow_m3_s == 0 for connection in equal.connections)

    calm = _solve_network(
        pressure_test_network(), WindDirection.FRONT,
        replace(open_house, reference_wind_speed_mps=0),
    )
    assert calm.status is ScenarioStatus.ZERO_WIND
    assert calm.iterations == 0
    assert all(connection.airflow_m3_s == 0 for connection in calm.connections)

    disconnected = PreparedAirflowNetwork(
        (AirflowNode("room", NodeKind.ROOM, RoomId("room"), RoomType.LIVING_ROOM,
                     None, 20, 8),), (), (), 10,
    )
    unreferenced = _solve_network(disconnected, WindDirection.FRONT, open_house)
    assert unreferenced.status is ScenarioStatus.UNREFERENCED
    assert unreferenced.nodes[0].pressure_pa is None
    stagnant_metrics = _physical_metrics(disconnected, unreferenced)
    stagnant = stagnant_metrics.nodes[0]
    assert stagnant.air_age_status is MetricAvailability.STAGNANT
    assert stagnant.mean_air_age_s is None and stagnant.age_based_ach == 0
    assert stagnant_metrics.status is PhysicalMetricsStatus.COMPLETE

    closed = pressure_test_network()
    closed_connections = tuple(
        replace(connection, category=OpeningCategory.MAIN_ENTRANCE)
        for connection in closed.connections
    )
    closed_result = _solve_network(
        replace(closed, connections=closed_connections), WindDirection.FRONT
    )
    assert closed_result.status is ScenarioStatus.UNREFERENCED
    assert all(not connection.active and connection.airflow_m3_s == 0 for connection in closed_result.connections)


def test_multi_node_solution_conserves_flow_and_reports_numerical_failure():
    result = _solve_network(
        pressure_test_network(2), WindDirection.FRONT,
        VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE),
        PressureSolverConfig(absolute_airflow_tolerance_m3_s=1e-9,
                             relative_airflow_tolerance=1e-8),
    )
    first = next(node for node in result.nodes if node.node_id == "room:0")
    second = next(node for node in result.nodes if node.node_id == "room:1")
    flows = [connection.airflow_m3_s for connection in result.connections]
    assert first.pressure_pa > second.pressure_pa
    assert all(flow > 0 for flow in flows)
    assert max(flows) - min(flows) < 1e-7
    assert result.maximum_conservation_residual_m3_s < 1e-7

    failed = _solve_network(
        pressure_test_network(2), WindDirection.FRONT,
        VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE),
        PressureSolverConfig(max_iterations=1, relative_airflow_tolerance=0,
                             absolute_airflow_tolerance_m3_s=1e-20, minimum_damping=1),
    )
    assert failed.status is ScenarioStatus.FAILED
    assert all(node.pressure_pa is None for node in failed.nodes if node.room_id is not None)
    assert failed.diagnostics
    failed_metrics = _physical_metrics(pressure_test_network(2), failed)
    assert failed_metrics.status is PhysicalMetricsStatus.FAILED
    assert all(metric.metric_status is MetricAvailability.FAILED for metric in failed_metrics.nodes)


@pytest.mark.parametrize("outflow", [2.0, 1.99999])
def test_source_tracing_handles_indirect_and_mixed_airflow_paths(outflow):
    nodes = (
        AirflowNode("outside", NodeKind.EXTERIOR, None, None, None, None, None),
        AirflowNode("kitchen", NodeKind.ROOM, RoomId("kitchen"), RoomType.KITCHEN, None, 10, 4),
        AirflowNode("bedroom", NodeKind.ROOM, RoomId("bedroom"), RoomType.BEDROOM, None, 10, 4),
        AirflowNode("back", NodeKind.EXTERIOR, None, None, None, None, None),
    )
    connections = (
        AirflowConnection("out-k", "outside", "kitchen", OpeningCategory.GENERAL_WINDOW,
                          "kw", 1, 1, 1, 1, 1, .6, None, 0, WindDirection.FRONT, None),
        AirflowConnection("out-b", "outside", "bedroom", OpeningCategory.GENERAL_WINDOW,
                          "bw", 1, 1, 1, 1, 1, .6, None, 0, WindDirection.FRONT, None),
        AirflowConnection("k-b", "kitchen", "bedroom", OpeningCategory.INTERNAL_DOOR,
                          "door", 1, 2, 2, 1, 2, .65, None, 0, None, None),
        AirflowConnection("b-back", "bedroom", "back", OpeningCategory.GENERAL_WINDOW,
                          "bb", 1, 1, 1, 1, 1, .6, None, 0, WindDirection.BACK, None),
    )
    network = PreparedAirflowNetwork(nodes, connections, (), 10)
    flows = (1.0, 1.0, 1.0, outflow)
    pressure = PressureNetworkSolution(
        WindDirection.FRONT, 2.0, VentilationScenario.OPEN_HOUSE, ScenarioStatus.CONVERGED,
        1, 0.0,
        tuple(NodePressureResult(
            node.id, node.room_id, 0.0,
            PressureReferenceStatus.PRESCRIBED_EXTERIOR if node.kind is NodeKind.EXTERIOR
            else PressureReferenceStatus.SOLVED,
            None if node.kind is NodeKind.EXTERIOR else 0.0,
        ) for node in nodes),
        tuple(ConnectionFlowResult(connection.id, connection.start_node_id, connection.end_node_id,
                                   connection.effective_area_m2, 0.0, flow, True)
              for connection, flow in zip(connections, flows, strict=True)),
        (),
    )
    result = _physical_metrics(network, pressure)
    assert result.status is PhysicalMetricsStatus.COMPLETE
    kitchen, bedroom = result.nodes
    kitchen_in = dict(kitchen.incoming_source_fractions)
    kitchen_out = dict(kitchen.outgoing_source_fractions)
    bedroom_in = dict(bedroom.incoming_source_fractions)
    assert kitchen_in[RoomType.KITCHEN] == 0
    assert kitchen_out[RoomType.KITCHEN] == 1
    assert isclose(bedroom_in[RoomType.KITCHEN], 0.5)
    assert all(0 <= value <= 1 for _, value in bedroom.incoming_source_fractions if value is not None)


def test_hallway_room_metrics_exclude_internal_passage_exchange():
    nodes = (
        AirflowNode("out-left", NodeKind.EXTERIOR, None, None, None, None, None),
        AirflowNode("hall:0", NodeKind.HALLWAY_SECTION, RoomId("hall"), RoomType.HALLWAY, None, 2, 1, 0),
        AirflowNode("hall:1", NodeKind.HALLWAY_SECTION, RoomId("hall"), RoomType.HALLWAY, None, 2, 1, 1),
        AirflowNode("out-right", NodeKind.EXTERIOR, None, None, None, None, None),
    )
    connections = (
        AirflowConnection("entry", "out-left", "hall:0", OpeningCategory.GENERAL_WINDOW,
                          "entry", 1, 1, 1, 1, 1, .6, None, 0, WindDirection.FRONT, None),
        AirflowConnection("passage", "hall:0", "hall:1", OpeningCategory.VIRTUAL_HALLWAY_PASSAGE,
                          None, 1, 2, 2, 1, 2, None, .08, 0, None, None, True, False, 1),
        AirflowConnection("bypass", "hall:0", "out-right", OpeningCategory.GENERAL_WINDOW,
                          "bypass", 1, 1, 1, 1, 1, .6, None, 0, WindDirection.BACK, None),
        AirflowConnection("exit", "hall:1", "out-right", OpeningCategory.GENERAL_WINDOW,
                          "exit", 1, 1, 1, 1, 1, .6, None, 0, WindDirection.BACK, None),
    )
    network = PreparedAirflowNetwork(nodes, connections, (), 10)
    connection_flows = (1.0, .4, .6, .4)
    pressure = PressureNetworkSolution(
        WindDirection.FRONT, 2.0, VentilationScenario.OPEN_HOUSE, ScenarioStatus.CONVERGED,
        1, 0.0,
        tuple(NodePressureResult(
            node.id, node.room_id, 0,
            PressureReferenceStatus.PRESCRIBED_EXTERIOR if node.kind is NodeKind.EXTERIOR
            else PressureReferenceStatus.SOLVED,
            None if node.kind is NodeKind.EXTERIOR else 0,
        ) for node in nodes),
        tuple(ConnectionFlowResult(connection.id, connection.start_node_id, connection.end_node_id,
                                   connection.effective_area_m2, 0, flow, True)
              for connection, flow in zip(connections, connection_flows, strict=True)),
        (),
    )
    result = _physical_metrics(network, pressure)
    hallway = result.rooms[0]
    assert hallway.section_node_ids == ("hall:0", "hall:1")
    assert hallway.volume_m3 == 4
    assert hallway.incoming_airflow_m3_s == 1
    assert hallway.outgoing_airflow_m3_s == 1
    assert hallway.total_ach == 900
    assert hallway.direct_outdoor_ach == 900
    assert hallway.mean_air_age_s == 4.5


def test_straight_hallway_resistance_is_distributed_across_sections():
    config = VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE)
    tight_solver = PressureSolverConfig(absolute_airflow_tolerance_m3_s=1e-10,
                                        relative_airflow_tolerance=1e-9)

    def hallway_network(section_count):
        nodes = [AirflowNode("outside:left", NodeKind.EXTERIOR, None, None, None, None, None)]
        nodes.extend(
            AirflowNode(f"hall:{index}", NodeKind.HALLWAY_SECTION, RoomId("hall"),
                        RoomType.HALLWAY, None, 2.8, 1.0, index)
            for index in range(section_count)
        )
        nodes.append(AirflowNode("outside:right", NodeKind.EXTERIOR, None, None, None, None, None))
        connections = [
            AirflowConnection("entry", "outside:left", "hall:0", OpeningCategory.GENERAL_WINDOW,
                              "left", 1, 1, 1, 1, 1, .6, None, 0, WindDirection.FRONT, None),
        ]
        for index in range(section_count - 1):
            connections.append(AirflowConnection(
                f"passage:{index}", f"hall:{index}", f"hall:{index + 1}",
                OpeningCategory.VIRTUAL_HALLWAY_PASSAGE, None, 1, 2.8, 2.8,
                1, 2.8, None, .08, 0, None, None, True, False,
                4 / (section_count - 1),
            ))
        connections.append(AirflowConnection(
            "exit", f"hall:{section_count - 1}", "outside:right",
            OpeningCategory.GENERAL_WINDOW, "right", 1, 1, 1, 1, 1, .6,
            None, 0, WindDirection.BACK, None,
        ))
        return PreparedAirflowNetwork(tuple(nodes), tuple(connections), (), 10)

    flows = [
        _solve_network(hallway_network(count), WindDirection.FRONT, config, tight_solver)
        .connections[0].airflow_m3_s
        for count in (2, 4)
    ]
    assert isclose(flows[0], flows[1], rel_tol=1e-6, abs_tol=1e-10)


def test_prepared_configuration_is_reused_and_geometry_changes_rejected():
    hall = FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hall", rectangle(0, 0, 40, 10))
    config = VentilationConfig(reference_wind_speed_mps=0, ceiling_height_m=3.0)
    network = _prepare_network(FloorPlan(hall.boundary, [hall]), config)
    assert _solve_network(network, WindDirection.FRONT, config).status is ScenarioStatus.ZERO_WIND
    with pytest.raises(ValueError, match="geometry configuration"):
        _solve_network(network, WindDirection.FRONT, replace(config, ceiling_height_m=3.1))
    with pytest.raises(ValueError, match="unit scale"):
        _solve_network(network, WindDirection.FRONT,
                              replace(config, project_units_per_meter=20))
    result = _solve_network(network, WindDirection.FRONT,
                                   replace(config, scenario=VentilationScenario.OPEN_HOUSE))
    assert result.scenario is VentilationScenario.OPEN_HOUSE


def _two_window_plan():
    room = FloorPlanRoom(RoomId("room"), RoomType.LIVING_ROOM, "Room", rectangle(0, 0, 40, 40))
    openings = [
        FloorPlanOpening(OpeningId("front"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
                         Point(10, 0), Point(30, 0), (room.id,)),
        FloorPlanOpening(OpeningId("back"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
                         Point(10, 40), Point(30, 40), (room.id,)),
    ]
    return FloorPlan(room.boundary, [room], openings)


def test_high_level_analysis_reuses_one_network_and_runs_all_directions(monkeypatch):
    original_prepare = ventilation_analysis.prepare_airflow_network
    prepared = []

    def prepare_once(*args, **kwargs):
        network = original_prepare(*args, **kwargs)
        prepared.append(network)
        return network

    monkeypatch.setattr(ventilation_analysis, "prepare_airflow_network", prepare_once)
    weights = tuple((direction, (index + 1) / 36) for index, direction in enumerate(WindDirection))
    config = VentilationConfig(wind_direction_weights=weights)
    result = _analyze_network(_two_window_plan(), config)

    assert result.status is AnalysisStatus.COMPLETE
    assert len(prepared) == 1
    assert len(result.directions) == len(WindDirection)
    assert tuple(item.wind_direction for item in result.directions) == tuple(WindDirection)
    assert tuple(item.weight for item in result.directions) == tuple(weight for _, weight in weights)
    assert all(item.pressure_solution.scenario is VentilationScenario.NORMAL_USE for item in result.directions)
    room = result.rooms[0]
    assert len(room.directional_metrics) == 8
    assert room.metric_summaries
    assert result.preparation_duration_s > 0
    assert result.total_duration_s >= result.preparation_duration_s

    open_house = _analyze_network(
        _two_window_plan(), replace(config, scenario=VentilationScenario.OPEN_HOUSE)
    )
    assert open_house.scenario is VentilationScenario.OPEN_HOUSE
    assert all(item.pressure_solution.scenario is VentilationScenario.OPEN_HOUSE for item in open_house.directions)
    normal_flow = result.directions[0].pressure_solution.connections[0].airflow_m3_s
    open_flow = open_house.directions[0].pressure_solution.connections[0].airflow_m3_s
    assert normal_flow is not None and open_flow is not None
    assert isclose(abs(open_flow), 2 * abs(normal_flow), rel_tol=1e-6)


def test_directional_aggregation_keeps_extrema_and_custom_weighted_mean():
    values = tuple(
        (direction, (index + 1) / 36, float(index), False)
        for index, direction in enumerate(WindDirection)
    )
    summary = ventilation_analysis._summary(values)
    assert isclose(summary.weighted_mean, sum(weight * value for _, weight, value, _ in values))
    assert summary.minimum == 0 and summary.minimum_direction is WindDirection.FRONT
    assert summary.maximum == 7 and summary.maximum_direction is WindDirection.FRONT_RIGHT
    assert summary.status is AggregateMetricStatus.COMPLETE


def test_stagnant_ages_are_unbounded_and_remain_valid():
    room = FloorPlanRoom(RoomId("room"), RoomType.LIVING_ROOM, "Room", rectangle(0, 0, 20, 20))
    result = _analyze_network(FloorPlan(room.boundary, [room]))
    assert result.status is AnalysisStatus.COMPLETE
    aggregate = result.rooms[0]
    age = dict(aggregate.metric_summaries)["mean_air_age_s"]
    age_ach = dict(aggregate.metric_summaries)["age_based_ach"]
    assert len(aggregate.stagnant_directions) == 8
    assert age.weighted_mean is None and age.weighted_mean_unbounded
    assert age.maximum is None and age.maximum_unbounded
    assert age_ach.weighted_mean == 0
    assert age_ach.status is AggregateMetricStatus.COMPLETE


def test_hallway_sections_retain_geometry_and_all_directional_metrics():
    hallway = FloorPlanRoom(
        RoomId("hall"), RoomType.HALLWAY, "Hall",
        Polygon((Point(0, 0), Point(20, 0), Point(20, 10), Point(30, 10),
                 Point(30, 20), Point(0, 20))),
    )
    result = _analyze_network(FloorPlan(hallway.boundary, [hallway]))
    assert len(result.hallway_sections) == 2
    for section in result.hallway_sections:
        assert section.geometry is not None
        assert len(section.directional_metrics) == 8
        assert tuple(item.wind_direction for item in section.directional_metrics) == tuple(WindDirection)


def test_failed_direction_is_retained_and_marks_analysis_incomplete(monkeypatch):
    original_solve = ventilation_analysis.solve_airflow_network

    def fail_back(network, direction, config, solver_config):
        result = original_solve(network, direction, config, solver_config)
        if direction is WindDirection.BACK:
            return replace(result, status=ScenarioStatus.FAILED)
        return result

    monkeypatch.setattr(ventilation_analysis, "solve_airflow_network", fail_back)
    result = _analyze_network(_two_window_plan())
    assert result.status is AnalysisStatus.INCOMPLETE
    assert len(result.directions) == 8
    failed = next(item for item in result.directions if item.wind_direction is WindDirection.BACK)
    assert failed.status.value == "failed"
    assert failed.physical_metrics is not None
    assert any(item.wind_direction is WindDirection.BACK for item in result.diagnostics)
    assert WindDirection.BACK in result.rooms[0].failed_directions
    assert result.rooms[0].status is AggregateMetricStatus.PARTIAL
    assert dict(result.rooms[0].metric_summaries)["total_ach"].weighted_mean is None

    zero_weight = tuple(
        (direction, 0.0 if direction is WindDirection.BACK else 1 / 7)
        for direction in WindDirection
    )
    zero_weight_result = _analyze_network(
        _two_window_plan(), VentilationConfig(wind_direction_weights=zero_weight)
    )
    assert zero_weight_result.status is AnalysisStatus.INCOMPLETE
    assert dict(zero_weight_result.rooms[0].metric_summaries)["total_ach"].weighted_mean is not None


def test_duplicate_directional_weights_are_rejected():
    weights = tuple((direction, 1 / 8) for direction in WindDirection)
    with pytest.raises(ValueError, match="wind weights"):
        VentilationConfig(wind_direction_weights=weights[:-1] + ((WindDirection.FRONT, 1 / 8),))


def test_unbounded_age_maximum_has_no_finite_value():
    summary = ventilation_analysis._summary((
        (WindDirection.FRONT, 0.5, 12.0, False),
        (WindDirection.BACK, 0.5, None, True),
    ))
    assert summary.minimum == 12.0
    assert summary.maximum is None and summary.maximum_unbounded
    assert summary.maximum_direction is WindDirection.BACK


def test_air_age_failure_marks_room_aggregate_partial(monkeypatch):
    original_metrics = ventilation_analysis.calculate_physical_metrics

    def fail_age(network, pressure, config):
        result = original_metrics(network, pressure, config)
        if pressure.wind_direction is WindDirection.FRONT:
            return replace(result, status=PhysicalMetricsStatus.PARTIAL, rooms=tuple(
                replace(room, air_age_status=MetricAvailability.FAILED,
                        mean_air_age_s=None, age_based_ach=None)
                for room in result.rooms
            ))
        return result

    monkeypatch.setattr(ventilation_analysis, "calculate_physical_metrics", fail_age)
    result = _analyze_network(_two_window_plan())
    assert result.status is AnalysisStatus.INCOMPLETE
    assert result.rooms[0].status is AggregateMetricStatus.PARTIAL
    assert WindDirection.FRONT in result.rooms[0].failed_directions


@pytest.mark.parametrize("scenario", [VentilationScenario.NORMAL_USE, VentilationScenario.OPEN_HOUSE])
def test_high_airflow_convergence_respects_metrics_conservation_limit(scenario):
    prepared = pressure_test_network(2)
    # Asymmetric large openings produce a nontrivial high-flow pressure solution.
    prepared = replace(prepared, connections=tuple(
        replace(connection, physical_area_m2=connection.physical_area_m2 * (12 if index == 0 else 8))
        for index, connection in enumerate(prepared.connections)
    ))
    config = VentilationConfig(scenario=scenario)
    # A deliberately loose relative criterion must not bypass conservation.
    pressure = _solve_network(
        prepared, WindDirection.FRONT, config,
        PressureSolverConfig(relative_airflow_tolerance=0.1),
    )
    assert pressure.status is ScenarioStatus.CONVERGED
    assert pressure.maximum_conservation_residual_m3_s <= PhysicalMetricsConfig().conservation_residual_tolerance_m3_s
    assert _physical_metrics(prepared, pressure).status is PhysicalMetricsStatus.COMPLETE


def test_garage_retains_network_metrics_but_has_no_room_assessment():
    prepared = pressure_test_network(2, room_types=[RoomType.GARAGE, RoomType.LIVING_ROOM])
    pressure = _solve_network(prepared, WindDirection.FRONT)
    physical = _physical_metrics(prepared, pressure)
    assert any(node.room_type is RoomType.GARAGE for node in physical.nodes)
    assert all(room.room_type is not RoomType.GARAGE for room in physical.rooms)
    analysis = ventilation_analysis.analyze_prepared_airflow_network(
        prepared, VentilationConfig(), PressureSolverConfig(), PhysicalMetricsConfig()
    ).result
    assert all(room.room_type is not RoomType.GARAGE for room in analysis.rooms)
    assert any(node.room_type is RoomType.GARAGE for node in analysis.prepared_network.nodes)


def test_owner_only_living_veranda_window_connects_to_veranda():
    living = FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 10, 30, 40))
    veranda = FloorPlanRoom(RoomId("veranda"), RoomType.VERANDA, "Veranda", rectangle(0, 0, 30, 10))
    window = FloorPlanOpening(OpeningId("shared-window"), OpeningType.WINDOW,
                              OpeningPurpose.DAYLIGHT, Point(10, 10), Point(18, 10), (living.id,))
    plan = FloorPlan(rectangle(0, 0, 30, 40), [living, veranda], [window])
    network = _prepare_network(plan)
    connection = next(c for c in network.connections if c.opening_id == "shared-window")
    assert connection.category is OpeningCategory.GENERAL_WINDOW
    assert {connection.start_node_id, connection.end_node_id} == {
        node.id for node in network.nodes if node.room_id in (living.id, veranda.id)
    }
    assert connection.orientation is None
    veranda_owned = _prepare_network(
        replace(plan, openings=[replace(window, connected_room_ids=(veranda.id,))])
    )
    veranda_connection = next(
        c for c in veranda_owned.connections if c.opening_id == "shared-window"
    )
    assert {veranda_connection.start_node_id, veranda_connection.end_node_id} == {
        node.id for node in veranda_owned.nodes
        if node.room_id in (living.id, veranda.id)
    }
    unrelated = FloorPlanRoom(
        RoomId("unrelated"), RoomType.BEDROOM, "Bedroom", rectangle(40, 0, 50, 10)
    )
    unrelated_plan = replace(
        plan,
        boundary=rectangle(0, 0, 50, 40),
        rooms=[living, veranda, unrelated],
        openings=[replace(window, connected_room_ids=(unrelated.id,))],
    )
    from fpg_core.floor_plan_ventilation.exceptions import VentilationPreparationError

    with pytest.raises(VentilationPreparationError, match="room association disagrees"):
        _prepare_network(unrelated_plan)


def test_owner_only_window_connects_both_enclosed_shared_wall_rooms():
    living = FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 20, 30))
    bedroom = FloorPlanRoom(RoomId("bedroom"), RoomType.BEDROOM, "Bedroom", rectangle(20, 0, 40, 30))
    window = FloorPlanOpening(
        OpeningId("shared-window"), OpeningType.WINDOW, OpeningPurpose.DAYLIGHT,
        Point(20, 10), Point(20, 18), (living.id,),
    )
    plan = FloorPlan(rectangle(0, 0, 40, 30), [living, bedroom], [window])

    network = _prepare_network(plan)
    connection = next(item for item in network.connections if item.opening_id == "shared-window")

    assert {connection.start_node_id, connection.end_node_id} == {
        f"room:{living.id}", f"room:{bedroom.id}"
    }
    assert connection.orientation is None
