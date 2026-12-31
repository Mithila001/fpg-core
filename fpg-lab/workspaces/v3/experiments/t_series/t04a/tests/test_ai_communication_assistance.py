import json
from pathlib import Path

from infrastructure.ai_communication.assistance import get_connectivity, get_opening_opportunities
from infrastructure.ai_communication.context import create_task_context
from infrastructure.evaluation.contracts import parse_requirements_toml
from infrastructure.evaluation.policy import load_policy_file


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
    assert opportunity["assurance"] == "locally_suitable"


def test_existing_opening_is_removed_from_available_intervals():
    opening = {"id": "door", "kind": "door", "role": "connection",
               "segment": [[40, 10], [40, 20]], "rooms": ["living", "hall"]}
    result = get_opening_opportunities(_context(), _candidate((opening,)), role="connection",
                                       room_pairs=(("living", "hall"),), kind="passage")
    segments = [item["wall_segment"] for item in result.to_dict()["data"]["opportunities"]]
    assert segments == [[[40.0, 0.0], [40.0, 10.0]], [[40.0, 20.0], [40.0, 30.0]]]


def test_connectivity_separates_adjacency_from_opening_access():
    data = get_connectivity(_context(), _candidate()).to_dict()["data"]
    assert data["adjacency"][0]["shared_wall_length"] == 30
    assert data["adjacency"][0]["accessible"] is False
    assert data["reachable_from_main_entrance"] == []
    assert {"living", "hall"} <= set(data["undetermined_destinations"])
    assert data["missing_required_room_ids"]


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


def test_unmatched_opening_is_not_reported_as_navigable():
    opening = {"id": "bad_door", "kind": "door", "role": "connection",
               "segment": [[50, 5], [50, 15]], "rooms": ["living", "hall"]}
    data = get_connectivity(_context(), _candidate((opening,))).data
    assert data["opening_connections"][0]["status"] == "unmatched"
    assert data["opening_connections"][0]["navigable"] is False
