import json
from pathlib import Path

from infrastructure.ai_communication import analyze_partial_candidate, create_task_context
from infrastructure.evaluation import load_policy_file, parse_requirements_toml


ROOT = Path(__file__).resolve().parents[1]


def _context():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8"))
    return create_task_context(requirements, policy)


def test_partial_candidate_reports_geometry_without_complete_validity_claim():
    candidate = {
        "schema_version": 1,
        "rooms": [{"id": "bedroom_1", "type": "bedroom",
                   "polygon": [[0, 0], [40, 0], [40, 35], [0, 35]]}],
        "openings": [],
    }
    result = analyze_partial_candidate(_context(), json.dumps(candidate), include_remaining_space=True)
    assert result.status.value == "ok"
    assert result.data["complete_plan_validity"] == "not_evaluated"
    assert result.data["rooms"][0]["area"] == 1400
    assert result.data["inventory"]["missing_required_room_ids"]
    assert result.data["remaining_space"]["fit_claim"] == "not_established"
    assert result.data["exterior_exposure"][0]["status"] == "provisional"
    assert result.data["exterior_exposure"][0]["length"] == 150
    assert len(result.data["exterior_exposure"][0]["segments"]) == 4
    assert result.to_dict()["data"]["complete_plan_validity"] == "not_evaluated"


def test_partial_candidate_rejects_duplicate_selector_and_malformed_geometry():
    candidate = {"schema_version": 1, "rooms": [], "openings": []}
    result = analyze_partial_candidate(_context(), json.dumps(candidate), room_ids=["x", "x"])
    assert result.status.value == "invalid_input"
    malformed = {"schema_version": 1, "rooms": [{"id": "room", "type": "bedroom",
                 "polygon": [[0, 0], [10, 10], [0, 10], [10, 0]]}], "openings": []}
    result = analyze_partial_candidate(_context(), json.dumps(malformed))
    assert result.status.value == "partial"
    assert result.data["geometry_errors"][0]["room_id"] == "room"


def test_partial_candidate_can_limit_relationships_to_room_pairs():
    candidate = {
        "schema_version": 1,
        "rooms": [
            {"id": "living", "type": "living_room", "polygon": [[0, 0], [20, 0], [20, 20], [0, 20]]},
            {"id": "kitchen", "type": "kitchen", "polygon": [[20, 0], [40, 0], [40, 20], [20, 20]]},
            {"id": "bedroom", "type": "bedroom", "polygon": [[40, 0], [60, 0], [60, 20], [40, 20]]},
        ],
        "openings": [],
    }
    result = analyze_partial_candidate(_context(), json.dumps(candidate), room_pairs=[("living", "kitchen")])
    assert [pair["room_ids"] for pair in result.data["adjacent_pairs"]] == [["kitchen", "living"]]


def test_partial_candidate_reports_l_shape_overlap_and_outside_boundary():
    candidate = {
        "schema_version": 1,
        "rooms": [
            {"id": "living", "type": "living_room",
             "polygon": [[0, 0], [20, 0], [20, 10], [10, 10], [10, 20], [0, 20]]},
            {"id": "kitchen", "type": "kitchen", "polygon": [[5, 5], [15, 5], [15, 15], [5, 15]]},
            {"id": "bedroom", "type": "bedroom", "polygon": [[-10, 0], [0, 0], [0, 10], [-10, 10]]},
        ],
        "openings": [],
    }
    result = analyze_partial_candidate(_context(), json.dumps(candidate))
    assert result.status.value == "partial"
    assert result.data["rooms"][0]["area"] == 300
    assert not result.data["rooms"][2]["contained_in_buildable_boundary"]
    assert any(item["area"] > 0 for item in result.data["overlaps"])


def test_partial_candidate_topics_omit_unrequested_geometry():
    candidate = {"schema_version": 1, "rooms": [{"id": "living", "type": "living_room",
                 "polygon": [[0, 0], [20, 0], [20, 20], [0, 20]]}], "openings": []}
    result = analyze_partial_candidate(_context(), json.dumps(candidate), topics=["exterior_exposure"])
    assert "exterior_exposure" in result.data
    assert "rooms" not in result.data
    assert "adjacent_pairs" not in result.data


def test_partial_room_measurements_use_parent_usable_width_policy():
    candidate = {"schema_version": 1, "rooms": [{"id": "bedroom_1", "type": "bedroom",
                 "polygon": [[0, 0], [40, 0], [40, 35], [0, 35]]}], "openings": []}
    result = analyze_partial_candidate(_context(), json.dumps(candidate))
    dimensions = result.data["rooms"][0]["requested_dimensions"]
    assert dimensions["minimum_usable_width"]["required"] == 25
    assert dimensions["minimum_usable_width"]["satisfaction"] == "satisfied"
    assert dimensions["minimum_usable_width"]["witness"] is not None


def test_focused_room_query_checks_overlaps_with_unselected_submitted_rooms():
    candidate = {"schema_version": 1, "rooms": [
        {"id": "living_room_1", "type": "living_room", "polygon": [[0, 0], [30, 0], [30, 30], [0, 30]]},
        {"id": "bedroom_1", "type": "bedroom", "polygon": [[20, 10], [40, 10], [40, 25], [20, 25]]},
    ], "openings": []}
    result = analyze_partial_candidate(_context(), json.dumps(candidate), room_ids=["living_room_1"])
    assert result.status.value == "partial"
    assert result.data["inventory"]["submitted_room_ids"] == ["living_room_1", "bedroom_1"]
    assert result.data["inventory"]["selected_room_ids"] == ["living_room_1"]
    assert result.data["overlaps"] == [{"room_ids": ["bedroom_1", "living_room_1"], "area": 150.0}]


def test_partial_analysis_keeps_unaffected_room_when_geometry_is_unsupported():
    candidate = {"schema_version": 1, "rooms": [
        {"id": "living_room_1", "type": "living_room", "polygon": [[0, 0], [20, 0], [10, 15], [0, 20]]},
        {"id": "bedroom_1", "type": "bedroom", "polygon": [[40, 0], [70, 0], [70, 30], [40, 30]]},
    ], "openings": []}
    result = analyze_partial_candidate(_context(), json.dumps(candidate))
    assert result.status.value == "partial"
    assert result.data["rooms"][0]["measurement_status"] == "unavailable"
    assert result.data["rooms"][1]["area"] == 900
    assert result.data["rooms"][1]["measurement_assurance"] == "verified_geometry"


def test_partial_analysis_reports_geometric_distance_and_candidate_fingerprint():
    candidate = {"schema_version": 1, "rooms": [
        {"id": "living_room_1", "type": "living_room", "polygon": [[0, 0], [20, 0], [20, 20], [0, 20]]},
        {"id": "kitchen_1", "type": "kitchen", "polygon": [[30, 0], [50, 0], [50, 20], [30, 20]]},
    ], "openings": []}
    result = analyze_partial_candidate(_context(), json.dumps(candidate))
    relation = result.data["room_relationships"][0]
    assert relation["geometric_distance"] == 10
    assert relation["distance_kind"].startswith("straight-line")
    assert result.data["candidate_fingerprint"]


def test_partial_analysis_returns_garage_and_veranda_usable_region_witnesses():
    candidate = {"schema_version": 1, "rooms": [
        {"id": "garage_1", "type": "garage", "polygon": [[0, 0], [60, 0], [60, 50], [0, 50]]},
        {"id": "veranda_1", "type": "veranda", "polygon": [[70, 0], [100, 0], [100, 20], [70, 20]]},
    ], "openings": []}
    result = analyze_partial_candidate(_context(), json.dumps(candidate))
    rooms = {room["room_id"]: room["requested_dimensions"] for room in result.data["rooms"]}
    assert rooms["garage_1"]["vehicle_region"]["satisfaction"] == "satisfied"
    assert rooms["garage_1"]["vehicle_region"]["witness"] is not None
    assert rooms["veranda_1"]["usable_region"]["satisfaction"] == "satisfied"


def test_partial_analysis_reuses_validated_hallway_clearance_semantics():
    candidate = {"schema_version": 1, "rooms": [
        {"id": "hallway_1", "type": "hallway", "polygon": [[0, 0], [100, 0], [100, 20], [0, 20]]},
    ], "openings": [
        {"id": "hall_in", "kind": "door", "role": "secondary_entrance",
         "segment": [[20, 0], [30, 0]], "rooms": ["hallway_1"]},
        {"id": "hall_out", "kind": "door", "role": "secondary_entrance",
         "segment": [[60, 20], [70, 20]], "rooms": ["hallway_1"]},
    ]}
    result = analyze_partial_candidate(_context(), json.dumps(candidate))
    clearance = result.data["rooms"][0]["requested_dimensions"]["hallway_clearance"]
    assert clearance["status"] in {"pass", "undetermined", "fail"}
    assert clearance["opening_ids"] == ["hall_in", "hall_out"]
