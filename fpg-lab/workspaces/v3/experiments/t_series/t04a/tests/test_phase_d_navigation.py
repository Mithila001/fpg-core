from dataclasses import replace
from pathlib import Path

from shapely.geometry import box

from infrastructure.evaluation import evaluate, load_policy_file, load_policy_toml, parse_candidate_json, parse_requirements_json
from infrastructure.evaluation.domain import Candidate, Opening, OpeningKind, OpeningRole, Point2, Polygon2, Room, RoomType
from infrastructure.evaluation.mandatory.circulation import _opening_region_starts, _owned_navigable_ensuite, _route_reachable, _routing_checks
from infrastructure.evaluation.evaluators.circulation_relationships import _ci09_service_route
from infrastructure.evaluation.mandatory import circulation as circulation_module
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


def test_service_route_distance_is_deferred_to_functional_evaluation():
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
    assert all(item.rule_id != "CI-09" for item in results)
    facts = next((item for item in results if item.rule_id == "CI-01"), None)
    assert facts is not None
    navigation = _routing_checks(
        candidate, requirements, policy,
        {"living": box(0, 0, 20, 20), "kitchen": box(20, 0, 40, 20)},
        {"service"}, {}, with_facts=True,
    )[1]
    ci09 = _ci09_service_route(candidate, policy, {"service"}, navigation)
    assert ci09.status == "measured"
    assert ci09.measurements["routes"][0]["opening_id"] == "service"


def test_service_route_resolves_room_type_penalties_to_candidate_room_ids():
    _, _, policy = _inputs()
    rooms = (
        Room("source", RoomType.LIVING_ROOM, _rect(0, 0, 20, 20)),
        Room("kitchen", RoomType.KITCHEN, _rect(60, 0, 80, 20)),
        Room("dining", RoomType.DINING_ROOM, _rect(20, 0, 40, 20)),
        Room("veranda", RoomType.VERANDA, _rect(40, 0, 60, 20)),
    )
    service = Opening("service", OpeningKind.DOOR, OpeningRole.SECONDARY_ENTRANCE,
                      (Point2(0, 5), Point2(0, 15)), ("source",))
    candidate = Candidate(rooms, (service,))
    safe = {"source": (box(0, 0, 20, 20),), "kitchen": (box(60, 0, 80, 20),),
            "dining": (box(20, 0, 40, 20),), "veranda": (box(40, 0, 60, 20),)}
    portals = {
        ("sd", ("source", 0), ("dining", 0)): ((20, 10), (20, 10)),
        ("dk", ("dining", 0), ("kitchen", 0)): ((40, 10), (60, 10)),
        ("sv", ("source", 0), ("veranda", 0)): ((20, 10), (40, 10)),
        ("vk", ("veranda", 0), ("kitchen", 0)): ((60, 10), (60, 10)),
    }
    result = _ci09_service_route(candidate, policy, {"service"},
        {"safe_regions": safe, "portal_centers": portals})
    route = result.measurements["routes"][0]
    assert route["traversed_rooms"] == ("source", "dining", "kitchen")
    assert route["intermediate_penalty"] == 15
    policy_text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8").replace(
        "dining_room = 15, living_room = 30, veranda = 100",
        "dining_room = 100, living_room = 30, veranda = 0")
    alternate = _ci09_service_route(candidate, load_policy_toml(policy_text), {"service"},
        {"safe_regions": safe, "portal_centers": portals})
    assert alternate.measurements["routes"][0]["traversed_rooms"] == ("source", "veranda", "kitchen")


def _bathroom_route_candidate(with_hallway=False):
    if with_hallway:
        rooms = (Room("bed", RoomType.BEDROOM, _rect(0, 0, 20, 20)),
                 Room("hall", RoomType.HALLWAY, _rect(20, 0, 25, 20)),
                 Room("bath", RoomType.BATHROOM, _rect(25, 0, 45, 20)),
                 Room("bed2", RoomType.BEDROOM, _rect(60, 0, 80, 20)))
        openings = (
            Opening("bed_hall", OpeningKind.DOOR, OpeningRole.CONNECTION,
                    (Point2(20, 5), Point2(20, 15)), ("bed", "hall")),
            Opening("hall_bath", OpeningKind.DOOR, OpeningRole.CONNECTION,
                    (Point2(25, 5), Point2(25, 15)), ("hall", "bath")),
        )
    else:
        rooms = (Room("bed", RoomType.BEDROOM, _rect(0, 0, 20, 20)),
                 Room("bath_a", RoomType.BATHROOM, _rect(20, 0, 40, 20)),
                 Room("bath_b", RoomType.BATHROOM, _rect(0, 20, 20, 40)))
        openings = (
            Opening("door_a", OpeningKind.DOOR, OpeningRole.CONNECTION,
                    (Point2(20, 5), Point2(20, 15)), ("bed", "bath_a")),
            Opening("door_b", OpeningKind.DOOR, OpeningRole.CONNECTION,
                    (Point2(5, 20), Point2(15, 20)), ("bed", "bath_b")),
        )
    return Candidate(rooms, openings)


def test_any_per_source_accepts_valid_destination_with_inconclusive_alternative(monkeypatch):
    _, requirements, policy = _inputs()
    policy_text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8").replace(
        'requirement_id = "bedroom_to_common_bathroom"\nrule_id = "CI-03"',
        'requirement_id = "bedroom_to_common_bathroom"\nrule_id = "CI-03"\nmax_distance = 100')
    route_policy = load_policy_toml(policy_text)
    def route(source, target, *_args, **_kwargs):
        return None if target == "bath_b" else (10.0, ("bed", "bath_a"), ("door_a",), 0.0, ())
    monkeypatch.setattr(circulation_module, "portal_route", route)
    candidate = _bathroom_route_candidate()
    valid = {room.id: box(float(room.polygon.vertices[0].x), float(room.polygon.vertices[0].y),
                          float(room.polygon.vertices[2].x), float(room.polygon.vertices[2].y))
             for room in candidate.rooms}
    results = _routing_checks(candidate, requirements, route_policy, valid,
        {opening.id for opening in candidate.openings}, {})
    ci03 = next(item for item in results if item.rule_id == "CI-03")
    assert ci03.status == "pass"
    assert any(row["destination_room_id"] == "bath_b" and row["assurance"] == "inconclusive"
               for row in ci03.measurements["routes"])


def test_intermediate_uncertain_region_preserves_localized_route_uncertainty(monkeypatch):
    _, requirements, policy = _inputs()
    candidate = _bathroom_route_candidate(with_hallway=True)
    valid = {room.id: box(float(room.polygon.vertices[0].x), float(room.polygon.vertices[0].y),
                          float(room.polygon.vertices[2].x), float(room.polygon.vertices[2].y))
             for room in candidate.rooms}
    monkeypatch.setattr(circulation_module, "_grid_rectangle", lambda *_args, **_kwargs: (None, False))
    results = _routing_checks(candidate, requirements, policy, valid,
        {opening.id for opening in candidate.openings}, {})
    ci03 = next(item for item in results if item.rule_id == "CI-03")
    assert ci03.status == "fail"
    assert ci03.measurements["analysis_complete"] is False
    assert any("bed2" in finding.subjects for finding in ci03.findings)


def test_critical_maximum_uses_shorter_feasible_route_over_lower_penalty_alternative(monkeypatch):
    _, requirements, _ = _inputs()
    policy_text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8").replace(
        'requirement_id = "kitchen_to_dining"\nrule_id = "CI-04"',
        'requirement_id = "kitchen_to_dining"\nrule_id = "CI-04"\nmax_distance = 60')
    policy_text = policy_text.replace(
        "intermediate_room_penalties = {}\naggregation = \"worst_target\"\npreferred_detour = 1.3",
        'intermediate_room_penalties = { living_room = 0, veranda = 20 }\naggregation = "worst_target"\npreferred_detour = 1.3')
    policy = load_policy_toml(policy_text)
    candidate = Candidate((
        Room("kitchen", RoomType.KITCHEN, _rect(0, 0, 20, 20)),
        Room("dining", RoomType.DINING_ROOM, _rect(20, 0, 40, 20)),
    ), ())
    monkeypatch.setattr(circulation_module, "_route_reachable", lambda *_args, **_kwargs: True)
    observed = {}
    def route(_source, _target, _navigation, _forbidden=(), penalties=None, **_kwargs):
        observed["penalties"] = penalties
        if penalties:
            return (100.0, ("kitchen", "living", "dining"), (), 0.0, ())
        return (50.0, ("kitchen", "veranda", "dining"), (), 20.0, ())
    monkeypatch.setattr(circulation_module, "portal_route", route)
    valid = {"kitchen": box(0, 0, 20, 20), "dining": box(20, 0, 40, 20)}
    results = _routing_checks(candidate, requirements, policy, valid, set(), {})
    ci04 = next(item for item in results if item.rule_id == "CI-04")
    assert ci04.status == "pass"
    assert observed["penalties"] == {}
    assert ci04.measurements["routes"][0]["route_distance"] == 50
    assert ci04.measurements["routes"][0]["within_maximum_distance"] is True
