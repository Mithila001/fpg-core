from dataclasses import replace
from pathlib import Path

from infrastructure.evaluation import (
    load_policy_file,
    parse_candidate_json,
    parse_requirements_json,
)
from infrastructure.evaluation.domain import (
    Candidate,
    Opening,
    OpeningKind,
    OpeningRole,
    Point2,
    Polygon2,
    Room,
    RoomType,
)
from infrastructure.evaluation.evaluators.circulation_relationships import _route, evaluate
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[1]


def _inputs():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate = parse_candidate_json((ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8"))
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    matched = frozenset(opening.id for opening in candidate.openings)
    safe_regions = {}
    graph = {}
    navigable = set()
    for room in candidate.rooms:
        safe_regions[room.id] = [Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices]).buffer(-3, join_style="mitre")]
        graph[(room.id, 0)] = set()
    for opening in candidate.openings:
        if len(opening.rooms) == 2 and opening.kind.value != "window":
            left, right = opening.rooms
            graph[(left, 0)].add((right, 0))
            graph[(right, 0)].add((left, 0))
            navigable.add(opening.id)
    navigation = {"safe_regions": safe_regions, "portal_graph": graph, "navigable_openings": frozenset(navigable)}
    return candidate, requirements, policy, matched, navigation


def test_ci06_and_ci08_use_configured_routine_portal_routes():
    _, requirements, policy, _, _ = _inputs()
    rooms = (
        Room("living", RoomType.LIVING_ROOM, Polygon2((Point2(0, 0), Point2(20, 0), Point2(20, 20), Point2(0, 20)))),
        Room("kitchen", RoomType.KITCHEN, Polygon2((Point2(20, 0), Point2(40, 0), Point2(40, 20), Point2(20, 20)))),
        Room("dining", RoomType.DINING_ROOM, Polygon2((Point2(40, 0), Point2(60, 0), Point2(60, 20), Point2(40, 20)))),
    )
    openings = (
        Opening("living_kitchen", OpeningKind.DOOR, OpeningRole.CONNECTION, (Point2(20, 5), Point2(20, 15)), ("kitchen", "living")),
        Opening("kitchen_dining", OpeningKind.DOOR, OpeningRole.CONNECTION, (Point2(40, 5), Point2(40, 15)), ("dining", "kitchen")),
    )
    candidate = Candidate(rooms, openings)
    matched = frozenset(opening.id for opening in openings)
    safe_regions = {room.id: [Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices]).buffer(-3, join_style="mitre")] for room in rooms}
    graph = {("living", 0): {("kitchen", 0)}, ("kitchen", 0): {("living", 0), ("dining", 0)}, ("dining", 0): {("kitchen", 0)}}
    from infrastructure.evaluation.mandatory.circulation import _routing_checks
    shapes = {room.id: Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices]) for room in rooms}
    _, navigation = _routing_checks(candidate, requirements, policy, shapes, matched, {}, with_facts=True)
    results = {item.rule_id: item for item in evaluate(candidate, requirements, policy, matched=matched, navigation=navigation)}
    assert results["CI-06"].status == "measured", (results["CI-06"].reason, results["CI-06"].measurements)
    assert results["CI-06"].measurements["routes"]
    assert all(route["assurance"] == "shortest_path_in_modeled_clearance_graph" for route in results["CI-06"].measurements["routes"])
    assert results["CI-08"].status == "measured"
    assert {route["family"] for route in results["CI-08"].measurements["routes"]}
    assert all("intermediate_penalty" in route for route in results["CI-08"].measurements["routes"])


def test_ci07_measures_simple_hallway_use_without_relying_on_one_shortest_path():
    candidate, requirements, policy, matched, navigation = _inputs()
    hallway = Room("hall", RoomType.HALLWAY, Polygon2((
        Point2(100, 0), Point2(110, 0), Point2(110, 40), Point2(100, 40),
    )))
    candidate = replace(candidate, rooms=(*candidate.rooms, hallway))
    navigation["safe_regions"]["hall"] = [Polygon([(100, 0), (110, 0), (110, 40), (100, 40)]).buffer(-3, join_style="mitre")]
    navigation["portal_graph"][("hall", 0)] = {("living", 0), ("kitchen", 0)}
    navigation["portal_graph"][("living", 0)].add(("hall", 0))
    navigation["portal_graph"][("kitchen", 0)].add(("hall", 0))
    results = {item.rule_id: item for item in evaluate(candidate, requirements, policy, matched=matched, navigation=navigation)}
    assert results["CI-07"].status == "measured"
    assert results["CI-07"].raw_score == 100
    assert results["CI-07"].measurements["hallways"][0]["classification"] == "useful"


def test_re01_is_disabled_while_geometric_grouping_remains_active():
    candidate, requirements, policy, matched, navigation = _inputs()
    results = {item.rule_id: item for item in evaluate(candidate, requirements, policy, matched=matched, navigation=navigation)}
    assert results["RE-01"].status == "disabled"
    assert results["RE-01"].raw_score is None
    assert results["RE-02"].status == "measured"
    communal = [pair for pair in results["RE-02"].measurements["pairs"] if pair["subjects"] in (("kitchen", "living"), ("dining", "kitchen"), ("dining", "living"))]
    assert len(communal) == 3
    assert results["RE-03"].status == "measured"


def test_ci08_caps_room_penalties_before_shortest_distance_tie_break():
    graph = {
        "start": [("x", 1.0, "sx"), ("y", 2.0, "sy")],
        "x": [("start", 1.0, "sx"), ("z", 1.0, "xz")],
        "z": [("x", 1.0, "xz"), ("target", 1.0, "zt")],
        "y": [("start", 2.0, "sy"), ("target", 2.0, "yt")],
        "target": [("z", 1.0, "zt"), ("y", 2.0, "yt")],
    }
    distance, path, _, penalty = _route("start", "target", graph, penalties={"x": 60, "z": 60, "y": 100})
    assert path == ("start", "x", "z", "target")
    assert distance == 3
    assert penalty == 100



def test_ci07_identifies_unserved_branch_in_tree_shaped_hallway():
    from infrastructure.evaluation.evaluators.circulation_relationships import _unused_hallway_branches
    from shapely.geometry import box

    shape = box(0, 10, 30, 20).union(box(10, 20, 20, 30))
    left = Opening("left", OpeningKind.DOOR, OpeningRole.CONNECTION, (Point2(0, 10), Point2(0, 20)), ("hall", "a"))
    right = Opening("right", OpeningKind.DOOR, OpeningRole.CONNECTION, (Point2(30, 10), Point2(30, 20)), ("hall", "b"))
    assert _unused_hallway_branches(shape, (left, right)) == 100
