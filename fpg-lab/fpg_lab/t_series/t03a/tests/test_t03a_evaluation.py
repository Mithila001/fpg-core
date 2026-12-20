import json
import subprocess
import sys
from copy import deepcopy
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, Point

from fpg_lab.t_series.t03a.circulation import Graph, traffic_quality
from fpg_lab.t_series.t03a.circulation import evaluate as circulation
from fpg_lab.t_series.t03a.connections import Connections
from fpg_lab.t_series.t03a.evaluation import evaluate
from fpg_lab.t_series.t03a.exposure import evaluate as clearance
from fpg_lab.t_series.t03a.exposure import opportunities
from fpg_lab.t_series.t03a.geometry import Footprint, footprints, random_candidate
from fpg_lab.t_series.t03a.preparation import prepare, templates
from fpg_lab.t_series.t03a.settings import read_settings
from fpg_lab.t_series.t03a.ui import initial_candidate


def circle(room_id, room_type, x, y, radius=5):
    point = Point(x, y)
    return Footprint(room_id, room_type, x, y, 100, point.buffer(radius), point, radius, None)


def test_repeatable_evaluation_and_scoring_totals():
    request = templates()["Full"]
    spec = prepare(request, 2)
    candidate = random_candidate(spec, initial_candidate(spec), 123)
    original = deepcopy(candidate)
    envelope = {"specification_id": spec.identity, "points": candidate}
    first = evaluate(spec, envelope)
    assert first == evaluate(spec, envelope)
    assert candidate == original
    assert first["score"] == pytest.approx(first["critical_contribution"] + first["functional_contribution"])
    assert sum(row["critical_contribution"] + row["functional_contribution"]
               for row in first["evaluators"].values()) == pytest.approx(first["score"])
    assert len(first["evaluators"]) == 9
    assert all(value["functional"] is not None for name, value in first["evaluators"].items()
               if name in ("zone", "clearance", "distribution", "purity", "circulation", "traffic"))


def test_missing_optionals_and_zero_hallway_policy():
    request = deepcopy(templates()["Average"])
    request["rooms"] = [room for room in request["rooms"]
                        if room["room_type"] in ("bedroom", "bathroom", "living_room", "kitchen")]
    settings = read_settings()
    settings["hallway_count"]["min"] = 0
    spec = prepare(request, 0, settings)
    candidate = initial_candidate(spec)
    result = evaluate(spec, {"specification_id": spec.identity, "points": candidate},
                      settings=settings)
    assert result["evaluators"]["proximity"]["functional"] is None
    assert result["evaluators"]["traffic"]["functional"] is None
    assert result["evaluators"]["adjacency"]["critical"] < 100
    assert result["score"] == pytest.approx(result["critical_contribution"] + result["functional_contribution"])


def test_third_party_obstruction_and_hallway_separation():
    a, b, blocker = circle("a", "living_room", 0, 0), circle("b", "kitchen", 20, 0), circle("c", "bedroom", 10, 0, 3)
    settings = read_settings()
    clear = Connections([a, b], settings, 14).get("a", "b")
    blocked = Connections([a, b, blocker], settings, 14).get("a", "b")
    assert blocked["obstruction"] > clear["obstruction"]
    assert blocked["score"] < clear["score"]
    h1, h2, living = circle("h1", "hallway", 0, 0), circle("h2", "hallway", 0, 0), circle("living", "living_room", 0, 0)
    routes = [
        {"traffic": "public", "importance": 1, "path": {"rooms": ["h1", "h1"]}},
        {"traffic": "private", "importance": 1, "path": {"rooms": ["h2"]}},
    ]
    score, detail = traffic_quality([h1, h2], {"living_room": [living]}, routes, settings)
    assert detail["h1"]["public"] == 1
    assert detail["h1"]["classification"] == "public"
    assert detail["h2"]["classification"] == "private"
    assert score == pytest.approx(85)


def test_clearance_merges_obstructions():
    floor = SimpleNamespace(floor=SimpleNamespace(width=100, length=100))
    subject = circle("bed", "bedroom", 50, 50, 10)
    first = circle("first", "kitchen", 48, 25, 5)
    same = circle("same", "bathroom", 48, 25, 5)
    assert opportunities(floor, subject, [subject, first], "front") == pytest.approx(
        opportunities(floor, subject, [subject, first, same], "front"))


def test_opening_policy_and_hallway_nodes():
    floor = SimpleNamespace(floor=SimpleNamespace(width=100, length=100), room_relations=())
    living = circle("living", "living_room", 10, 20)
    axis = LineString([(23, 20), (27, 20)])
    hallway = Footprint("hall", "hallway", 25, 20, 100, axis.buffer(5), axis, 5, "horizontal")
    kitchen = circle("kitchen", "kitchen", 40, 20)
    veranda = circle("veranda", "veranda", 60, 20)
    garage = circle("garage", "garage", 70, 20)
    rooms = [living, hallway, kitchen, veranda, garage]
    settings = read_settings()
    connections = Connections(rooms, settings, 14)
    graph = Graph(floor, rooms, connections,
                  [("living_room", "hallway"), ("kitchen", "hallway")], settings)
    assert graph.route("living", "kitchen", "public") is not None
    assert graph.route("garage", "veranda", "public") is None


def test_equal_distance_routes_prefer_higher_connection_quality():
    graph = Graph.__new__(Graph)
    graph.rooms = {key: SimpleNamespace(room_type=kind) for key, kind in (
        ("living", "living_room"), ("hall_a", "hallway"),
        ("hall_b", "hallway"), ("kitchen", "kitchen"))}
    graph.transit = {"always": ["hallway"], "public": []}
    graph.edges, graph.positions, graph.room_order = {}, {}, {
        "living": 0, "hall_a": 1, "hall_b": 2, "kitchen": 3}
    graph.route_cache = {}
    for node, position in ((("living", 0), (0, 0)), (("hall_a", 0), (5, 0)),
                           (("hall_b", 0), (5, 1)), (("kitchen", 0), (10, 0))):
        graph.node(node, position)
    graph.edge(("living", 0), ("hall_a", 0), 40, 5)
    graph.edge(("hall_a", 0), ("kitchen", 0), 40, 5)
    graph.edge(("living", 0), ("hall_b", 0), 90, 5)
    graph.edge(("hall_b", 0), ("kitchen", 0), 90, 5)
    route = graph.route("living", "kitchen", "public")
    assert route["distance"] == 10
    assert route["quality"] == 90
    assert route["rooms"] == ["living", "hall_b", "kitchen"]


def test_candidate_fingerprint_rejects_different_preparation():
    request = templates()["Average"]
    spec = prepare(request, 1)
    candidate = {"specification_id": "unrelated", "points": initial_candidate(spec)}
    with pytest.raises(ValueError, match="does not match"):
        evaluate(spec, candidate)


def test_area_shortfall_preserves_room_minima():
    request = templates()["Average"]
    prepared = prepare(request, 1)
    floor = SimpleNamespace(width=10, length=10)
    spec = SimpleNamespace(floor=floor, rooms=prepared.rooms, size=request["size"])
    candidate = initial_candidate(spec)
    rooms, shortfall = footprints(spec, candidate, request["size"])
    assert shortfall > 0
    for room, reference in zip(rooms, spec.rooms, strict=True):
        assert room.nominal_area >= reference.size.min_area


def test_living_front_rule_only_without_veranda():
    floor = SimpleNamespace(floor=SimpleNamespace(width=100, length=100))
    living = circle("living", "living_room", 50, 30, 10)
    kitchen = circle("kitchen", "kitchen", 50, 70, 10)
    veranda = circle("veranda", "veranda", 50, 10, 5)
    settings = read_settings()
    _, _, without = clearance(floor, [living, kitchen], settings)
    _, _, with_veranda = clearance(floor, [living, kitchen, veranda], settings)
    def has_living_measurement(data):
        return any(row["room_id"] == "living" and row["direction"] == "front"
                   for row in data["length_measurements"])
    assert has_living_measurement(without)
    assert not has_living_measurement(with_veranda)


def test_bounded_hallway_witnesses_and_shared_hall_limit():
    floor = SimpleNamespace(floor=SimpleNamespace(width=120, length=100), room_relations=())
    living = circle("living", "living_room", 2, 5)
    kitchen = circle("kitchen", "kitchen", 10, 5)
    dining = circle("dining", "dining_room", 60, 5)
    halls = []
    for index, y in enumerate((10, 20, 30), 1):
        axis = LineString([(0, y), (100, y)])
        halls.append(Footprint(f"h{index}", "hallway", 50, y, 1000,
                               axis.buffer(5), axis, 5, "horizontal"))
    rooms = [living, kitchen, dining, *halls]
    room_map = {room.room_id: room for room in rooms}
    allowed_links = {frozenset(pair) for pair in (
        ("living", "h1"), ("h1", "h2"), ("h2", "h3"),
        ("kitchen", "h1"), ("dining", "h1"))}

    class ControlledConnections:
        settings = {"maximum_gap": 15, "maximum_obstruction": .2}

        def get(self, left, right):
            ids = tuple(sorted((left, right)))
            points = []
            for current, other in ((ids[0], ids[1]), (ids[1], ids[0])):
                room, neighbor = room_map[current], room_map[other]
                points.append((neighbor.x, room.y) if room.room_type == "hallway" else (room.x, room.y))
            return {"rooms": ids, "points": points, "gap": 0 if frozenset(ids) in allowed_links else 100,
                    "obstruction": 0, "score": 100}

    allowed_types = [("living_room", "hallway"), ("hallway", "hallway"),
                     ("kitchen", "hallway"), ("dining_room", "hallway")]
    settings = read_settings()
    _, _, _, detail = circulation(floor, rooms, ControlledConnections(), allowed_types, settings)
    assert detail["critical"][1][0] == pytest.approx(200/3)
    assert detail["critical"][3][0] == 0
    room_map["dining"] = circle("dining", "dining_room", 35, 5)
    rooms[2] = room_map["dining"]
    _, _, _, detail = circulation(floor, rooms, ControlledConnections(), allowed_types, settings)
    assert detail["critical"][3][0] == 100


def test_headless_success_and_invalid_input():
    command = [sys.executable, "-B", "-m", "fpg_lab.t_series.t03a"]
    success = subprocess.run([*command, "--template", "Average", "--seed", "42"],
                             capture_output=True, text=True, check=True)
    assert json.loads(success.stdout)["status"] == "completed"
    failure = subprocess.run([*command, "--hallways", "99", "--seed", "42"],
                             capture_output=True, text=True, check=False)
    assert failure.returncode != 0
    assert json.loads(failure.stderr)["status"] == "invalid_input"
