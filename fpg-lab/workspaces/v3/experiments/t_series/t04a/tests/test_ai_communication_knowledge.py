import json
from dataclasses import replace
from pathlib import Path

from infrastructure.ai_communication.context import create_task_context
from infrastructure.ai_communication.knowledge import (
    get_architectural_rules,
    get_opening_requirements,
    get_quality_preferences,
    get_task_context,
)
from infrastructure.evaluation import load_policy_file, load_policy_toml, parse_requirements_toml
from infrastructure.evaluation.aggregation import QUALITY_IDS
from infrastructure.evaluation.engine import MANDATORY
from infrastructure.evaluation.domain import RoomRequirement, RoomType


ROOT = Path(__file__).resolve().parents[1]


def _context():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8"))
    return create_task_context(requirements, policy)


def test_essential_context_and_rule_capabilities_are_json_safe_and_registry_complete():
    context = _context()
    task = get_task_context(context)
    rules = get_architectural_rules(context).data["rules"]
    preferences = get_quality_preferences(context).data["rules"]

    assert task.data["site"]["buildable_polygon"]
    assert "maximum_occupied_area" not in task.data["site"]
    assert task.data["auxiliary_rooms"]["hallway_required_inventory"] is False
    assert {item["id"] for item in rules} == set(MANDATORY) | set(QUALITY_IDS)
    assert {item["id"] for item in preferences} == {
        item for item in QUALITY_IDS if context.policy.data["scoring"]["rules"][item]["enabled"]
    }
    assert not any(item["id"] == "UT-01" for item in task.data["mandatory_requirements"])
    assert get_architectural_rules(context, rule_ids=("UT-01",)).data["rules"][0]["applicability"] == "not_applicable"
    json.dumps(task.to_dict(), allow_nan=False)
    json.dumps(get_architectural_rules(context, topics=("privacy",)).to_dict(), allow_nan=False)


def test_opening_capability_reports_role_resolution_and_clearance_limit():
    context = _context()
    response = get_opening_requirements(
        context, roles=("connection",), kinds=("passage",), room_types=("kitchen",), detail="detailed"
    )
    item = response.data["requirements"][0]

    assert item["min_width"] == context.policy.data["openings"]["interior_door"]["min_width"]
    assert item["configured_kind_policy"]["min_width"] == context.policy.data["openings"]["passage"]["min_width"]
    assert item["configured_kind_policy"]["evaluated_by_runtime"] is False
    assert "does not measure asymmetric end distances" in response.limitations[2]
    assert "kind does not select a separate" in item["resolution"]
    assert item["quality_preferences"]["preferred_end_clearance"] == context.policy.data["scoring"]["rules"]["OP-09"]["preferred_end_clearance"]["passage"]
    window = get_opening_requirements(
        context, roles=("daylight",), kinds=("window",), room_types=("bathroom",), detail="detailed"
    ).data["requirements"][0]
    assert window["quality_preferences"]["preferred_end_clearance"] == context.policy.data["scoring"]["rules"]["OP-09"]["preferred_end_clearance"]["bathroom_window"]
    json.dumps(response.to_dict(), allow_nan=False)


def test_focused_mandatory_rules_include_resolved_policy_values():
    context = _context()
    response = get_architectural_rules(
        context, rule_ids=("DM-01", "EX-01", "CI-04", "CI-05", "OP-03")
    )
    rules = {item["id"]: item for item in response.data["rules"]}

    room_bounds = rules["DM-01"]["policy_settings"]["required_room_bounds"]
    assert {item["room_id"] for item in room_bounds} == {item.id for item in context.requirements.rooms}
    for item in room_bounds:
        room = next(room for room in context.requirements.rooms if room.id == item["room_id"])
        assert item["min_area"] == context.policy.data["room_sizes"][room.type.value][room.size]["min_area"]
        assert item["max_area"] == context.policy.data["room_sizes"][room.type.value][room.size]["max_area"]
    assert rules["EX-01"]["policy_settings"]["minimum_exterior_wall_length"]["bedroom"] == context.policy.data["rules"]["exterior_exposure"]["bedroom_min_length"]
    assert rules["CI-04"]["policy_settings"]["pedestrian_footprint_width"] == context.policy.data["rules"]["circulation"]["pedestrian_footprint_width"]
    assert rules["CI-05"]["policy_settings"]["hallway_clear_width"] == context.policy.data["rules"]["circulation"]["hallway_clear_width"]
    assert rules["OP-03"]["policy_settings"]["window_overrides_by_room_type"]["bathroom"]["min_width"] == context.policy.data["openings"]["window"]["bathroom"]["min_width"]
    assert get_architectural_rules(context, room_types=("garage",)).status.value == "ok"
    json.dumps(response.to_dict(), allow_nan=False)
    inventory = get_architectural_rules(context, rule_ids=("IN-01",)).data["rules"][0]
    assert "policy_settings" not in inventory


def test_quality_rule_responses_do_not_expose_scoring_internals():
    context = _context()
    response = get_quality_preferences(context)
    data = response.to_dict()

    def keys(value):
        if isinstance(value, dict):
            yield from value
            for item in value.values():
                yield from keys(item)
        elif isinstance(value, list):
            for item in value:
                yield from keys(item)

    assert not {"weight", "zero_score", "zero_aspect", "zero_usable_share"}.intersection(keys(data))
    rules = {rule["id"]: rule for rule in data["data"]["rules"]}
    assert rules["RE-01"]["policy_settings"]["preferred_distance"] == context.policy.data["scoring"]["rules"]["RE-01"]["preferred_distance"]
    assert rules["SI-02"]["policy_settings"]["relations"]["bathroom_bedroom"]["min_ratio"] == context.policy.data["scoring"]["rules"]["SI-02"]["relations"]["bathroom_bedroom"]["min_ratio"]


def test_untrusted_selectors_have_stable_input_and_resource_errors():
    context = _context()
    assert get_architectural_rules(context, rule_ids="DM-01").status.value == "invalid_input"
    assert get_opening_requirements(context, roles=None).status.value == "invalid_input"
    assert get_architectural_rules(context, topics=("privacy",) * 257).status.value == "resource_limit"


def test_ensuite_policy_runtime_mismatch_is_reported():
    policy_text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    policy = load_policy_toml(policy_text.replace("max_ensuites_per_bedroom = 1", "max_ensuites_per_bedroom = 2"))
    requirements = parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8"))
    requirements = replace(requirements, rooms=requirements.rooms + (
        RoomRequirement("attached_bathroom_2", RoomType.ATTACHED_BATHROOM, "medium", "bedroom_1"),
    ))
    context = create_task_context(requirements, policy)
    rule = get_architectural_rules(context, rule_ids=("IN-03",)).data["rules"][0]
    assert rule["policy_settings"]["max_ensuites_per_bedroom"] == 2
    assert "currently hard-caps" in rule["limitations"][0]
