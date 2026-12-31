from pathlib import Path

from infrastructure.evaluation import (
    evaluate,
    load_policy_file,
    parse_candidate_json,
    parse_requirements_json,
)
from infrastructure.visualization import geometry_payload

ROOT = Path(__file__).resolve().parents[1]


def _evaluate_fixture(name):
    candidate = parse_candidate_json((ROOT / f"fixtures/{name}.candidate.json").read_text(encoding="utf-8"))
    requirements = parse_requirements_json(
        (ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")
    )
    result = evaluate(candidate, requirements, policy=load_policy_file(ROOT / "configuration.default.toml"))
    return candidate, requirements, result


def test_ui_examples_match_the_evaluator_and_preserve_l_shaped_geometry():
    candidate, requirements, result = _evaluate_fixture("valid_l_shape")
    assert result.validity == "valid"
    veranda = next(room for room in candidate.rooms if room.id == "veranda")
    assert len(veranda.polygon.vertices) == 6
    payload = geometry_payload(candidate, requirements)
    rendered = next(room for room in payload["rooms"] if room["id"] == "veranda")
    assert rendered["ring"] == [[float(point.x), float(point.y)] for point in veranda.polygon.vertices]
    assert payload["front"] == "south"


def test_invalid_example_keeps_out_of_boundary_candidate_geometry_visible():
    candidate, requirements, result = _evaluate_fixture("invalid_outside_boundary")
    assert result.validity == "invalid"
    payload = geometry_payload(candidate, requirements)
    assert payload["bounds"][0] < 0


def test_evaluation_snapshot_retains_immutable_inputs_and_resolved_policy():
    import json
    from experiments.t_series.t04a.ui import _evaluate_snapshot
    from infrastructure.evaluation.domain import thaw

    candidate_text = (ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    requirements_text = (ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")
    _, detailed, provenance, snapshot = _evaluate_snapshot(candidate_text, requirements_text)
    assert snapshot["candidate"] == candidate_text
    assert snapshot["requirements"] == requirements_text
    assert json.loads(snapshot["policy"]) == thaw(load_policy_file(ROOT / "configuration.default.toml").data)
    assert snapshot["result"] == detailed
    assert detailed["provenance"]["policy_fingerprint"] == provenance["policy_fingerprint"]
