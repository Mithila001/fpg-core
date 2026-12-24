from dataclasses import replace
from math import isclose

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
from fpg_core.floor_plan_ventilation import (
    AirflowConnection,
    AirflowNode,
    NodeKind,
    OpeningCategory,
    PreparedAirflowNetwork,
    PressureSolverConfig,
    ScenarioStatus,
    VentilationConfig,
    VentilationScenario,
    WindDirection,
    exterior_boundary_pressures,
    prepare_airflow_network,
    solve_airflow_network,
)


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

    network = prepare_airflow_network(plan)
    hallway_nodes = [node for node in network.nodes if node.room_id == hallway.id]
    assert len(hallway_nodes) == 2
    assert all(node.kind is NodeKind.HALLWAY_SECTION and node.volume_m3 > 0 for node in hallway_nodes)
    assert sum(node.area_m2 for node in hallway_nodes) == 4.0
    living_node = next(node for node in network.nodes if node.room_id == living.id)
    assert living_node.area_m2 == 4.0 and living_node.volume_m3 == 11.2
    assert sum(connection.is_virtual for connection in network.connections) == 1
    assert len([c for c in network.connections if c.opening_id == "internal"]) == 1
    veranda_node = next(node for node in network.nodes if node.room_id == veranda.id)
    assert veranda_node.kind is NodeKind.EXTERIOR
    assert veranda_node.exposure_directions
    garage_connection = next(c for c in network.connections if c.is_synthetic)
    assert garage_connection.category is OpeningCategory.OPEN_GARAGE_ENTRANCE
    assert isclose(garage_connection.width_m, 2.0)
    assert isclose(garage_connection.physical_area_m2, 4.8)
    assert garage_connection.effective_area_m2 == garage_connection.physical_area_m2
    assert next(c for c in network.connections if c.opening_id == "window").width_m == 1.0


def test_normal_use_and_open_house_availability_are_distinct():
    normal = VentilationConfig()
    open_house = VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE)
    assert normal.availability_factor(OpeningCategory.MAIN_ENTRANCE) == 0
    assert open_house.availability_factor(OpeningCategory.MAIN_ENTRANCE) == 1


def test_long_straight_hallway_subdivision_is_opt_in():
    hall = FloorPlanRoom(RoomId("long-hall"), RoomType.HALLWAY, "Hall", rectangle(0, 0, 40, 10))
    plan = FloorPlan(hall.boundary, [hall])
    network = prepare_airflow_network(
        plan, VentilationConfig(max_straight_hallway_section_length_m=1.0)
    )
    assert len(network.nodes) == 4
    assert len([connection for connection in network.connections if connection.is_virtual]) == 3
    assert sum(connection.passage_length_m for connection in network.connections if connection.is_virtual) == 4.0
    assert sum(node.area_m2 for node in network.nodes) == 4.0


def pressure_test_network(interior_count=1, front=WindDirection.FRONT, back=WindDirection.BACK):
    rooms = [
        AirflowNode(f"room:{index}", NodeKind.ROOM, RoomId(f"r{index}"),
                    RoomType.LIVING_ROOM, None, 10.0, 4.0)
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
    result = solve_airflow_network(
        prepared, WindDirection.FRONT, config
    )
    node = next(item for item in result.nodes if item.node_id == "room:0")
    assert result.status is ScenarioStatus.CONVERGED
    assert isclose(node.pressure_pa, 0.36, abs_tol=1e-8)
    incoming, outgoing = result.connections
    assert incoming.airflow_m3_s > 0 and outgoing.airflow_m3_s > 0
    assert isclose(incoming.airflow_m3_s, outgoing.airflow_m3_s, abs_tol=1e-8)
    assert result.maximum_conservation_residual_m3_s < 1e-8


def test_equal_pressure_zero_wind_closed_and_unreferenced_components():
    open_house = VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE)
    equal = solve_airflow_network(
        pressure_test_network(front=WindDirection.FRONT, back=WindDirection.FRONT),
        WindDirection.FRONT, open_house,
    )
    assert equal.status is ScenarioStatus.ZERO_FLOW
    assert all(connection.airflow_m3_s == 0 for connection in equal.connections)

    calm = solve_airflow_network(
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
    unreferenced = solve_airflow_network(disconnected, WindDirection.FRONT, open_house)
    assert unreferenced.status is ScenarioStatus.UNREFERENCED
    assert unreferenced.nodes[0].pressure_pa is None

    closed = pressure_test_network()
    closed_connections = tuple(
        replace(connection, category=OpeningCategory.MAIN_ENTRANCE)
        for connection in closed.connections
    )
    closed_result = solve_airflow_network(
        replace(closed, connections=closed_connections), WindDirection.FRONT
    )
    assert closed_result.status is ScenarioStatus.UNREFERENCED
    assert all(not connection.active and connection.airflow_m3_s == 0 for connection in closed_result.connections)


def test_multi_node_solution_conserves_flow_and_reports_numerical_failure():
    result = solve_airflow_network(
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

    failed = solve_airflow_network(
        pressure_test_network(2), WindDirection.FRONT,
        VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE),
        PressureSolverConfig(max_iterations=1, relative_airflow_tolerance=0,
                             absolute_airflow_tolerance_m3_s=1e-20, minimum_damping=1),
    )
    assert failed.status is ScenarioStatus.FAILED
    assert all(node.pressure_pa is None for node in failed.nodes if node.room_id is not None)
    assert failed.diagnostics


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
        solve_airflow_network(hallway_network(count), WindDirection.FRONT, config, tight_solver)
        .connections[0].airflow_m3_s
        for count in (2, 4)
    ]
    assert isclose(flows[0], flows[1], rel_tol=1e-6, abs_tol=1e-10)


def test_prepared_configuration_is_reused_and_geometry_changes_rejected():
    import pytest

    hall = FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hall", rectangle(0, 0, 40, 10))
    config = VentilationConfig(reference_wind_speed_mps=0, ceiling_height_m=3.0)
    network = prepare_airflow_network(FloorPlan(hall.boundary, [hall]), config)
    assert solve_airflow_network(network, WindDirection.FRONT).status is ScenarioStatus.ZERO_WIND
    with pytest.raises(ValueError, match="geometry configuration"):
        solve_airflow_network(network, WindDirection.FRONT, replace(config, ceiling_height_m=3.1))
    result = solve_airflow_network(network, WindDirection.FRONT,
                                   replace(config, scenario=VentilationScenario.OPEN_HOUSE))
    assert result.scenario is VentilationScenario.OPEN_HOUSE
