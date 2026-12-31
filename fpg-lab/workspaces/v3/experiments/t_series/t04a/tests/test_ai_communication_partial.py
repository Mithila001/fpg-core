import json
from pathlib import Path

from infrastructure.ai_communication import create_task_context
from infrastructure.ai_communication.partial_analysis import analyze_partial_candidate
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
    assert result.status.value == "ok"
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
