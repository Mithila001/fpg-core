import json
from pathlib import Path

from infrastructure.ai_communication import (
    analyze_partial_candidate,
    create_task_context,
    evaluate_candidate,
    get_connectivity,
    get_evaluation_details,
    get_opening_opportunities,
    get_room_dimensions,
    get_task_context,
)
from infrastructure.evaluation import load_policy_file, parse_requirements_json


ROOT = Path(__file__).resolve().parents[1]


def test_direct_python_phase2_workflow():
    requirements = parse_requirements_json(
        (ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")
    )
    policy = load_policy_file(ROOT / "configuration.default.toml")
    context = create_task_context(requirements, policy)
    assert get_task_context(context).status.value == "ok"
    assert get_room_dimensions(context, "bedroom").status.value == "ok"

    partial_document = json.dumps({
        "schema_version": 1,
        "rooms": [{"id": "living", "type": "living_room",
                   "polygon": [[0, 0], [40, 0], [40, 40], [0, 40]]}],
        "openings": [],
    })
    partial = analyze_partial_candidate(context, partial_document, include_remaining_space=True)
    assert partial.data["complete_plan_validity"] == "not_evaluated"

    pair_document = json.dumps({
        "schema_version": 1,
        "rooms": [
            {"id": "living", "type": "living_room", "polygon": [[0, 0], [40, 0], [40, 40], [0, 40]]},
            {"id": "kitchen", "type": "kitchen", "polygon": [[40, 0], [60, 0], [60, 40], [40, 40]]},
        ],
        "openings": [],
    })
    opening_help = get_opening_opportunities(
        context, pair_document, role="connection", room_pairs=(("living", "kitchen"),), width=10
    )
    assert opening_help.data["opportunities"][0]["feasible_center_interval"]

    candidate = (ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    evaluation = evaluate_candidate(context, candidate)
    assert evaluation.data["validity"] == "valid"
    assert get_connectivity(context, candidate).data["opening_connections"]
    evidence = get_evaluation_details(
        context, evaluation.data["evaluation_id"], rule_ids=("DM-02",), room_ids=("bedroom",)
    )
    assert evidence.data["evidence_available"]
    assert evidence.data["rules"][0]["measurements"]

    revised = (ROOT / "fixtures/valid_l_shape.candidate.json").read_text(encoding="utf-8")
    revised_evaluation = evaluate_candidate(context, revised)
    assert revised_evaluation.data["evaluation_id"] != evaluation.data["evaluation_id"]
    json.dumps(revised_evaluation.to_dict(), allow_nan=False)
