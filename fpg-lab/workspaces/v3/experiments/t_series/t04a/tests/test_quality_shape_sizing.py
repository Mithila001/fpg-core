from dataclasses import replace
from pathlib import Path

from infrastructure.evaluation import (
    load_policy_file,
    parse_candidate_json,
    parse_requirements_json,
)
from infrastructure.evaluation.evaluators.shape_sizing import evaluate

ROOT = Path(__file__).resolve().parents[1]


def _inputs():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate = parse_candidate_json((ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8"))
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    return candidate, requirements, policy


def test_shape_rules_measure_actual_room_polygons_and_allow_l_shape():
    candidate, requirements, policy = _inputs()
    target = next(room for room in candidate.rooms if room.id == "living")
    # Concave L wing is broad and useful; it is not itself an appendage verdict.
    l_room = replace(target, polygon=parse_candidate_json(
        '{"schema_version":1,"rooms":[{"id":"living","type":"living_room",'
        '"polygon":[[0,0],[60,0],[60,30],[30,30],[30,60],[0,60]]}],"openings":[]}'
    ).rooms[0].polygon)
    candidate = replace(candidate, rooms=tuple(l_room if room.id == target.id else room for room in candidate.rooms))
    results = {item.rule_id: item for item in evaluate(candidate, requirements, policy)}
    assert results["SH-01"].status == "measured"
    assert results["SH-01"].raw_score is not None
    assert results["SH-02"].status == "blocked"
    assert results["SH-02"].raw_score is None
    assert results["SH-03"].status == "measured"
    assert results["SH-04"].status == "blocked"
    assert "veranda" in results["SH-04"].measurements["blocked_subjects"]
    assert any(row[0] == "living" for row in results["SH-04"].measurements["measured_subjects"])


def test_shape_score_is_monotone_for_rectangular_aspect_and_short_walls():
    candidate, requirements, policy = _inputs()
    baseline = {item.rule_id: item for item in evaluate(candidate, requirements, policy)}
    # Widening a room while preserving its short side worsens SH-01's core aspect.
    room = next(room for room in candidate.rooms if room.id == "living")
    points = room.polygon.vertices
    widened = replace(room, polygon=replace(room.polygon, vertices=tuple(
        replace(point, x=point.x * 2) for point in points
    )))
    changed = replace(candidate, rooms=tuple(widened if item.id == room.id else item for item in candidate.rooms))
    scores = {item.rule_id: item for item in evaluate(changed, requirements, policy)}
    assert scores["SH-01"].raw_score <= baseline["SH-01"].raw_score
    assert scores["SH-03"].raw_score is not None


def test_sizing_rules_respect_explicit_relations_and_applicability():
    candidate, requirements, policy = _inputs()
    bedrooms = [room for room in requirements.rooms if room.type.value == "bedroom"]
    requirements = replace(requirements, rooms=requirements.rooms + (replace(bedrooms[0], id="bedroom_2"),))
    candidate_bedroom = next(room for room in candidate.rooms if room.id == bedrooms[0].id)
    candidate = replace(candidate, rooms=candidate.rooms + (replace(candidate_bedroom, id="bedroom_2"),))
    results = {item.rule_id: item for item in evaluate(candidate, requirements, policy)}
    assert results["SI-01"].status == "not_applicable"
    assert results["SI-01"].raw_score is None
    assert results["SI-02"].status == "measured"
    assert 0 <= results["SI-02"].raw_score <= 100
    assert results["SI-03"].status == "measured"
    assert 0 <= results["SI-03"].raw_score <= 100


def test_unmatched_optional_type_does_not_create_a_relation_penalty():
    candidate, requirements, policy = _inputs()
    no_bath = replace(requirements, rooms=tuple(room for room in requirements.rooms if room.type.value != "bathroom"))
    results = {item.rule_id: item for item in evaluate(candidate, no_bath, policy)}
    assert "bathroom_bedroom" not in repr(results["SI-02"].measurements)

