import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

import infrastructure.ai_communication as ai_communication
from infrastructure.ai_communication import (
    CommunicationError,
    OperationStatus,
    Response,
    create_task_context,
)
from infrastructure.evaluation import load_policy_file, load_policy_toml, parse_requirements_toml


ROOT = Path(__file__).resolve().parents[1]


def _trusted_inputs():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_toml(
        (ROOT / "requirements.average.toml").read_text(encoding="utf-8")
    )
    return requirements, policy


def test_context_fingerprint_is_stable_and_tracks_trusted_inputs():
    requirements, policy = _trusted_inputs()
    original = create_task_context(requirements, policy)
    assert original.id == create_task_context(requirements, policy).id
    assert original.id == create_task_context(replace(requirements, rooms=tuple(reversed(requirements.rooms))), policy).id
    assert original.id != create_task_context(replace(requirements, front="north"), policy).id
    changed_policy = load_policy_toml(
        (ROOT / "configuration.default.toml")
        .read_text(encoding="utf-8")
        .replace("area_uncertainty = 0.000001", "area_uncertainty = 0.000002")
    )
    assert original.id != create_task_context(requirements, changed_policy).id
    with pytest.raises(FrozenInstanceError):
        original.id = "replacement"
    with pytest.raises(TypeError):
        policy.data["inventory"]["max_ensuites_per_bedroom"] = 2


def test_response_envelope_is_json_safe_and_omits_empty_optional_fields():
    requirements, policy = _trusted_inputs()
    context = create_task_context(requirements, policy)
    response = Response(
        "get_task_context",
        context.id,
        OperationStatus.OK,
        {"area": 36300.0, "room_ids": ("bedroom_1", "bedroom_2")},
    )
    document = response.to_dict()
    assert set(document) == {"schema_version", "capability", "context_id", "status", "data"}
    assert json.loads(json.dumps(document, allow_nan=False))["data"]["area"] == 36300.0


def test_response_serialization_rejects_nonfinite_or_internal_values():
    requirements, policy = _trusted_inputs()
    context = create_task_context(requirements, policy)
    with pytest.raises(ValueError, match="non-finite"):
        Response("x", context.id, OperationStatus.OK, {"area": float("nan")}).to_dict()
    with pytest.raises(TypeError, match="unsupported public response value"):
        Response("x", context.id, OperationStatus.OK, {"internal": object()}).to_dict()
    error = Response(
        "x", context.id, OperationStatus.INTERNAL_ERROR,
        error=CommunicationError("internal_error", "operation failed"),
    ).to_dict()
    assert error["error"] == {"code": "internal_error", "message": "operation failed"}


def test_public_catalogue_matches_implemented_capabilities():
    expected = {
        "get_task_context", "get_architectural_rules", "get_quality_preferences",
        "get_candidate_format", "get_area_budget", "get_room_dimensions",
        "get_opening_requirements",
        "analyze_partial_candidate", "get_opening_opportunities", "get_connectivity",
        "evaluate_candidate", "get_evaluation_details",
    }
    assert {item.id for item in ai_communication.get_capabilities()} == expected
    assert set(ai_communication.capabilities_json()[0]) >= {"id", "description", "purpose", "inputs", "output"}
    metadata = ai_communication.capabilities_json()
    assert all(item["input_fields"] and item["output_fields"] for item in metadata)
    assert all("accepted_types" in field and "required" in field
               for item in metadata for field in item["input_fields"])
    assert all(set(item["output_fields"]) == set(item["output_schema"]["properties"])
               for item in metadata)
    by_id = {item["id"]: item for item in metadata}
    assert "Start candidate design" in by_id["get_task_context"]["purpose"]
    assert "resolved settings" in by_id["get_architectural_rules"]["description"]
    assert "does not change mandatory acceptance" in by_id["get_quality_preferences"]["purpose"]
    assert "detail: compact or detailed" in by_id["get_candidate_format"]["filters"]
    assert "necessary condition only" in by_id["get_area_budget"]["purpose"]
    assert "required room ID" in by_id["get_room_dimensions"]["description"]
    assert "role and kind compatibility" in by_id["get_opening_requirements"]["description"]
    assert all(callable(getattr(ai_communication, name)) for name in expected)
    json.dumps(ai_communication.capabilities_json(), allow_nan=False)


def test_public_guard_normalizes_input_errors_and_checks_serialization():
    context = create_task_context(*_trusted_inputs())
    invalid = ai_communication.get_candidate_format(context, unexpected=True)
    assert invalid.status is OperationStatus.INVALID_INPUT
    assert invalid.error.code == "invalid_input"
    guarded = ai_communication._guard(
        "test", lambda ctx: Response("test", ctx.id, OperationStatus.OK, {"bad": object()})
    )
    failed = guarded(context)
    assert failed.status is OperationStatus.INTERNAL_ERROR
    assert failed.error.code == "internal_error"
    assert "object" not in failed.error.message
    def raises_type_error(ctx):
        raise TypeError("bug")

    internal_type_error = ai_communication._guard("test", raises_type_error)(context)
    assert internal_type_error.status is OperationStatus.INTERNAL_ERROR
