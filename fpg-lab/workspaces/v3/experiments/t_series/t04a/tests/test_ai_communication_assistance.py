import json
from dataclasses import replace
from pathlib import Path

from infrastructure.ai_communication.assistance import get_connectivity, get_opening_opportunities
from infrastructure.ai_communication.context import create_task_context
from infrastructure.evaluation.contracts import parse_requirements_toml
from infrastructure.evaluation.policy import load_policy_file
from infrastructure.evaluation.domain import freeze, thaw


ROOT = Path(__file__).resolve().parents[1]


def _context():
    return create_task_context(
        parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8")),
        load_policy_file(ROOT / "configuration.default.toml"),
    )


def _candidate(openings=()):
    return json.dumps({
        "schema_version": 1,
        "rooms": [
            {"id": "living", "type": "living_room", "polygon": [[0, 0], [40, 0], [40, 30], [0, 30]]},
            {"id": "hall", "type": "hallway", "polygon": [[40, 0], [60, 0], [60, 30], [40, 30]]},
        ],
        "openings": list(openings),
    })


def test_shared_wall_opportunity_uses_actual_segment_and_requested_width():
    result = get_opening_opportunities(_context(), _candidate(), role="connection",
                                       room_pairs=(("living", "hall"),), width=8)
    data = result.to_dict()["data"]
    assert len(data["opportunities"]) == 1
    opportunity = data["opportunities"][0]
    assert opportunity["wall_segment"] == [[40.0, 0.0], [40.0, 30.0]]
    assert opportunity["feasible_center_interval"] is not None
    assert opportunity["assurance"] == "local_requirements_checked"


def test_existing_opening_is_removed_from_available_intervals():
    opening = {"id": "door", "kind": "door", "role": "connection",
               "segment": [[40, 10], [40, 20]], "rooms": ["living", "hall"]}
    result = get_opening_opportunities(_context(), _candidate((opening,)), role="connection",
                                       room_pairs=(("living", "hall"),), kind="passage")
    segments = [item["wall_segment"] for item in result.to_dict()["data"]["opportunities"]]
    assert segments == [[[40.0, 0.0], [40.0, 9.99]], [[40.0, 20.01], [40.0, 30.0]]]


def test_geometric_opening_conflict_is_removed_even_with_different_owners():
    opening = {"id": "misowned", "kind": "door", "role": "connection",
               "segment": [[40, 10], [40, 20]], "rooms": ["hall"]}
    result = get_opening_opportunities(_context(), _candidate((opening,)), role="connection",
                                       room_pairs=(("living", "hall"),))
    segments = [item["wall_segment"] for item in result.data["opportunities"]]
    assert all(not (start[1] <= 10 and end[1] >= 10) for start, end in segments)
    assert all(not (start[1] <= 20 and end[1] >= 20) for start, end in segments)


def test_connectivity_separates_adjacency_from_opening_access():
    data = get_connectivity(_context(), _candidate()).to_dict()["data"]
    assert data["adjacency"][0]["shared_wall_length"] == 30
    assert data["adjacency"][0]["geometric_adjacency"] is True
    assert data["adjacency"][0]["validated_accessible"] is False
    assert data["reachable_from_main_entrance"] == []
    assert {"living", "hall"} <= set(data["undetermined_destinations"])
    assert data["missing_required_room_ids"]
    assert data["unreachable_established"] == []
    assert set(data["no_route_in_submitted_openings"]) == {"living", "hall"}


def test_privacy_sensitive_shared_wall_does_not_offer_passage():
    document = json.dumps({
        "schema_version": 1,
        "rooms": [
            {"id": "living", "type": "living_room", "polygon": [[0, 0], [40, 0], [40, 30], [0, 30]]},
            {"id": "bath", "type": "bathroom", "polygon": [[40, 0], [60, 0], [60, 30], [40, 30]]},
        ],
        "openings": [],
    })
    result = get_opening_opportunities(
        _context(), document, role="connection", kind="passage", room_pairs=(("living", "bath"),)
    )
    assert result.data["opportunities"] == []
    assert "privacy-sensitive" in result.data["excluded_pairs"][0]["reason"]

    prohibited = json.loads(document)
    prohibited["rooms"][1]["id"] = "bath"
    prohibited["openings"] = [{"id": "passage", "kind": "passage", "role": "connection",
                               "segment": [[40, 10], [40, 20]], "rooms": ["living", "bath"]}]
    connectivity = get_connectivity(_context(), json.dumps(prohibited)).data
    passage = connectivity["opening_connections"][0]
    assert passage["navigable"] is False
    assert passage["privacy_status"] == "violation"
    assert connectivity["reachable_from_main_entrance"] == []
    assert {"CI-02", "CI-03"} <= {item["rule_id"] for item in connectivity["functional_accessibility"]}


def test_unmatched_opening_is_not_reported_as_navigable():
    opening = {"id": "bad_door", "kind": "door", "role": "connection",
               "segment": [[50, 5], [50, 15]], "rooms": ["living", "hall"]}
    data = get_connectivity(_context(), _candidate((opening,))).data
    assert data["opening_connections"][0]["status"] == "unmatched"
    assert data["opening_connections"][0]["navigable"] is False


def test_invalid_main_entrance_cannot_seed_reachability():
    openings = [{"id": "main", "kind": "door", "role": "main_entrance",
                 "segment": [[0, 10], [0, 15]], "rooms": ["living"]}]
    data = get_connectivity(_context(), _candidate(openings)).data
    assert data["opening_connections"][0]["navigable"] is False
    assert data["reachable_from_main_entrance"] == []
    assert data["no_route_in_submitted_openings"]
    assert data["unreachable_established"] == []


def test_invalid_parallel_opening_does_not_remove_valid_portal():
    openings = [
        {"id": "main", "kind": "door", "role": "main_entrance",
         "segment": [[0, 8], [0, 24]], "rooms": ["living"]},
        {"id": "too_narrow", "kind": "door", "role": "connection",
         "segment": [[40, 2], [40, 6]], "rooms": ["living", "hall"]},
        {"id": "good", "kind": "door", "role": "connection",
         "segment": [[40, 12], [40, 24]], "rooms": ["living", "hall"]},
    ]
    data = get_connectivity(_context(), _candidate(openings)).data
    by_id = {item["opening_id"]: item for item in data["opening_connections"]}
    assert by_id["too_narrow"]["navigable"] is False
    assert by_id["good"]["navigable"] is True
    assert "hall" in data["reachable_from_main_entrance"]
    assert data["adjacency"][0]["validated_accessible"] is True


def test_opening_opportunities_accept_json_lists_and_reject_off_grid_width():
    ok = get_opening_opportunities(_context(), candidate_document=_candidate(), role="connection",
                                   room_pairs=[["living", "hall"]], width=8)
    assert ok.status.value in {"ok", "partial"}
    assert ok.data["opportunities"][0]["feasible_start_interval"] is not None
    bad = get_opening_opportunities(_context(), candidate_document=_candidate(), role="connection",
                                    room_pairs=[["living", "hall"]], width=8.005)
    assert bad.status.value == "invalid_input"


def test_connectivity_uses_candidate_document_parameter_name():
    result = get_connectivity(_context(), candidate_document=_candidate())
    assert result.status.value in {"ok", "partial"}


def test_daylight_selectors_and_opening_restrictions():
    context = _context()
    policy = thaw(context.policy.data)
    policy["openings"]["daylight"]["allow_living_veranda_interface"] = True
    context = replace(context, policy=replace(context.policy, data=freeze(policy)))
    document = json.loads(_candidate())
    document["rooms"][1]["type"] = "veranda"
    exterior = get_opening_opportunities(context, json.dumps(document), role="daylight", room_ids=["living"])
    interior = get_opening_opportunities(context, json.dumps(document), role="daylight", room_pairs=[["living", "hall"]])
    assert exterior.data["opportunities"] and all(len(item["rooms"]) == 1 for item in exterior.data["opportunities"])
    assert interior.data["opportunities"] and all(len(item["rooms"]) == 2 for item in interior.data["opportunities"])
    document["rooms"][1]["type"] = "hallway"
    assert not get_opening_opportunities(context, json.dumps(document), role="daylight", room_pairs=[["living", "hall"]]).data["opportunities"]
    document["openings"] = [{"id": "main", "kind": "door", "role": "main_entrance", "segment": [[0, 8], [0, 24]], "rooms": ["living"]}]
    assert not get_opening_opportunities(context, json.dumps(document), role="main_entrance", room_ids=["living"]).data["opportunities"]
    document["rooms"][1]["polygon"] = [[30, 0], [60, 0], [60, 30], [30, 30]]
    assert not get_opening_opportunities(context, json.dumps(document), role="daylight", room_ids=["living"]).data["opportunities"]
    document["rooms"][1]["polygon"] = [[40, 0], [60, 0], [60, 30], [45, 30]]
    assert not get_opening_opportunities(context, json.dumps(document), role="daylight", room_ids=["living"]).data["opportunities"]
    document["rooms"][1]["polygon"] = [[40, 0], [60, 0], [60, 30], [40, 30]]
    document["rooms"].append({"id": "duplicate", "type": "hallway", "polygon": [[40, 0], [60, 0], [60, 30], [40, 30]]})
    assert not get_opening_opportunities(context, json.dumps(document), role="connection", room_pairs=[["living", "hall"]]).data["opportunities"]
