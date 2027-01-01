from dataclasses import replace
from pathlib import Path

from shapely.geometry import box

from infrastructure.evaluation import evaluate, load_policy_file, parse_candidate_json, parse_requirements_json
from infrastructure.evaluation.domain import Candidate, Opening, OpeningKind, OpeningRole, Point2, Polygon2, Room, RoomType
from infrastructure.evaluation.mandatory.circulation import _owned_navigable_ensuite, _route_reachable, _routing_checks
from infrastructure.evaluation.spatial_analysis.navigation import portal_route


ROOT = Path(__file__).resolve().parents[1]


def _inputs():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate = parse_candidate_json((ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8"))
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    return candidate, requirements, policy


def _rect(x0, y0, x1, y1):
    return Polygon2(tuple(Point2(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))))


def test_portal_route_measures_direct_route_and_rejects_disconnected_walkable_regions():
    navigation = {
        "safe_regions": {"a": (box(0, 0, 20, 20),), "b": (box(20, 0, 40, 20),),
                         "isolated": (box(100, 0, 120, 20),)},
        "portal_centers": {("door", ("a", 0), ("b", 0)): ((20, 10), (20, 10))},
    }
    route = portal_route("a", "b", navigation)
    assert route is not None and route[0] == 20
    assert route[1:3] == (("a", "b"), ("door",))
    assert portal_route("a", "isolated", navigation) is None


def test_private_intermediate_is_rejected_by_route_policy_graph_search():
    candidate_rooms = (
        Room("living", RoomType.LIVING_ROOM, _rect(0, 0, 10, 10)),
        Room("bedroom", RoomType.BEDROOM, _rect(10, 0, 20, 10)),
        Room("kitchen", RoomType.KITCHEN, _rect(20, 0, 30, 10)),
    )
    graph = {
        ("living", 0): {("bedroom", 0)},
        ("bedroom", 0): {("living", 0), ("kitchen", 0)},
        ("kitchen", 0): {("bedroom", 0)},
    }
    requirement = next(item for item in _inputs()[2].route_requirements if item.requirement_id == "kitchen_to_dining")
    assert not _route_reachable("living", "kitchen", graph, candidate_rooms, requirement)


def test_ensuite_exemption_requires_owned_room_and_navigable_door():
    bedroom = Room("bed", RoomType.BEDROOM, _rect(0, 0, 20, 20))
    ensuite = Room("bath", RoomType.ATTACHED_BATHROOM, _rect(20, 0, 40, 20), "bed")
    door = Opening("door", OpeningKind.DOOR, OpeningRole.CONNECTION,
                   (Point2(20, 5), Point2(20, 15)), ("bed", "bath"))
    candidate = Candidate((bedroom, ensuite), (door,))
    safe = {"bed": (box(1, 1, 19, 19),), "bath": (box(21, 1, 39, 19),)}
    graph = {("bed", 0): {("bath", 0)}, ("bath", 0): {("bed", 0)}}
    assert _owned_navigable_ensuite(candidate, bedroom, graph, {"door"}, safe) == ensuite
    assert _owned_navigable_ensuite(candidate, bedroom, {}, {"door"}, safe) is None
    assert _owned_navigable_ensuite(candidate, bedroom, graph, set(), safe) is None
    unowned = replace(ensuite, attached_to=None)
    assert _owned_navigable_ensuite(replace(candidate, rooms=(bedroom, unowned)), bedroom, graph, {"door"}, safe) is None


def test_missing_main_entrance_blocks_required_access_without_functional_scoring():
    candidate, requirements, policy = _inputs()
    candidate = replace(candidate, openings=tuple(item for item in candidate.openings if item.role != OpeningRole.MAIN_ENTRANCE))
    result = evaluate(candidate, requirements, policy=policy)
    ci01 = next(item for item in result.rules if item.rule_id == "CI-01")
    assert ci01.status == "blocked"
    assert result.functional.status == "skipped"
    assert result.final_score is None


def test_service_entrance_without_clearance_route_to_kitchen_fails_ci09():
    _, requirements, policy = _inputs()
    living = Room("living", RoomType.LIVING_ROOM, _rect(0, 0, 20, 20))
    kitchen = Room("kitchen", RoomType.KITCHEN, _rect(20, 0, 40, 20))
    service = Opening("service", OpeningKind.DOOR, OpeningRole.SECONDARY_ENTRANCE,
                      (Point2(0, 5), Point2(0, 15)), ("living",))
    candidate = Candidate((living, kitchen), (service,))
    results, _ = _routing_checks(
        candidate, requirements, policy,
        {"living": box(0, 0, 20, 20), "kitchen": box(20, 0, 40, 20)},
        {"service"}, {}, with_facts=True,
    )
    ci09 = next(item for item in results if item.rule_id == "CI-09")
    assert ci09.status == "fail"
    assert any(finding.code == "SERVICE_ROUTE_UNAVAILABLE" for finding in ci09.findings)
