import json
from types import SimpleNamespace

from infrastructure.ai_communication.candidate_format import get_candidate_format
from infrastructure.ai_communication.contracts import OperationStatus
from infrastructure.evaluation.contracts import parse_candidate_json


def test_candidate_format_examples_are_accepted_by_canonical_parser():
    context = SimpleNamespace(id="context", requirements=SimpleNamespace(front="south"))
    response = get_candidate_format(context, detail="detailed")
    assert response.status is OperationStatus.OK
    examples = response.data["examples"]
    for field in ("rectangular_room", "l_shaped_room", "attached_bathroom_owner"):
        candidate = {"schema_version": 1, "rooms": [examples[field]], "openings": []}
        assert len(parse_candidate_json(json.dumps(candidate)).rooms) == 1
    for field in ("interior_connection", "exterior_window", "main_entrance"):
        candidate = {"schema_version": 1, "rooms": [], "openings": [examples[field]]}
        assert len(parse_candidate_json(json.dumps(candidate)).openings) == 1


def test_candidate_format_response_is_json_safe_and_rejects_bad_detail():
    context = SimpleNamespace(id="context", requirements=SimpleNamespace(front="south"))
    response = get_candidate_format(context)
    assert response.to_dict()["capability"] == "get_candidate_format"
    assert response.to_dict()["schema_version"] == 1
    assert "parser_contract" not in response.data
    assert set(response.data["examples"]) == {"candidate_skeleton"}
    assert set(response.data["validation"]) == {"parser", "evaluation"}
    assert len(get_candidate_format(context, detail="detailed").data["examples"]) == 6
    assert "parser_contract" in get_candidate_format(context, detail="detailed").data
    invalid = get_candidate_format(context, detail="verbose")
    assert invalid.status is OperationStatus.INVALID_INPUT
    assert invalid.error.fields == ("detail",)
