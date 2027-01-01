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


def _context(requirements_file="requirements.average.toml"):
    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_toml((ROOT / requirements_file).read_text(encoding="utf-8"))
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
        item["id"] for item in rules
        if item["classification"] == "quality"
        and item["policy_status"] == "enabled"
        and item["applicability"] == "applicable"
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

    assert item["min_width"] == context.policy.data["openings"]["passage"]["min_width"]
    assert item["configured_kind_policy"]["min_width"] == context.policy.data["openings"]["passage"]["min_width"]
    assert item["configured_kind_policy"]["evaluated_by_runtime"] is True
    assert "actual endpoint clearance" in response.limitations[2]
    assert "passage" in item["resolution"]
    assert item["quality_preferences"]["preferred_end_clearance"] == context.policy.data["scoring"]["rules"]["OP-09"]["preferred_end_clearance"]["passage"]
    window = get_opening_requirements(
        context, roles=("daylight",), kinds=("window",), room_types=("bathroom",), detail="detailed"
    ).data["requirements"][0]
    assert window["quality_preferences"]["preferred_end_clearance"] == context.policy.data["scoring"]["rules"]["OP-09"]["preferred_end_clearance"]["bathroom_window"]
    json.dumps(response.to_dict(), allow_nan=False)


def test_focused_mandatory_rules_include_resolved_policy_values():
    context = _context()
    response = get_architectural_rules(
        context, rule_ids=("DM-01", "EX-01", "CI-01", "CI-04", "CI-05", "OP-03")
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
    route = rules["CI-01"]["policy_settings"]["route_requirements"][0]
    configured_route = next(item for item in context.policy.route_requirements if item.rule_id == "CI-01")
    assert route["requirement_id"] == configured_route.requirement_id
    assert tuple(route["endpoint_exceptions"]) == configured_route.endpoint_exceptions
    assert route["conditional_exemption"] == configured_route.conditional_exemption
    assert rules["CI-05"]["policy_settings"]["hallway_clear_width"] == context.policy.data["rules"]["circulation"]["hallway_clear_width"]
    assert rules["OP-03"]["policy_settings"]["window_overrides_by_room_type"]["bathroom"]["min_width"] == context.policy.data["openings"]["window"]["bathroom"]["min_width"]
    assert get_architectural_rules(context, room_types=("garage",)).status.value == "ok"
    json.dumps(response.to_dict(), allow_nan=False)
    inventory = get_architectural_rules(context, rule_ids=("IN-01",)).data["rules"][0]
    assert "policy_settings" not in inventory
    recess = get_architectural_rules(context, rule_ids=("FP-02",)).data["rules"][0]["policy_settings"]
    assert "max_branches" in recess
    assert "max_nesting" in recess
    assert recess == context.policy.data["rules"]["inward_recess"]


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
    assert "RE-01" not in rules  # disabled geometric duplicate does not appear as a preference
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
    rule = get_architectural_rules(context, rule_ids=("IN-04",)).data["rules"][0]
    assert rule["policy_settings"]["max_ensuites_per_bedroom"] == 2
    assert rule["stage"] == "critical"
    assert "limitations" not in rule


def test_rule_guidance_uses_registry_stages_and_marks_diagnostic_and_retired_scoring():
    context = _context()
    rules = {item["id"]: item for item in get_architectural_rules(context).data["rules"]}

    assert {item["stage"] for item in rules.values()} == {"foundational", "critical", "functional"}
    assert rules["GE-05"]["stage"] == "foundational"
    assert rules["GE-05"]["scoring_behavior"] == "unscored; gates later stages"
    assert "Diagnostic measurement only" in rules["SH-03"]["description"]
    assert rules["SH-03"]["policy_status"] == "enabled"
    assert context.policy.data["scoring"]["rules"]["SH-03"]["weight"] == 0
    assert "Retired scoring rule" in rules["OP-10"]["description"]
    assert rules["OP-10"]["policy_status"] == "disabled"
    assert "Retired scoring rule" in rules["RE-01"]["description"]
    assert rules["RE-01"]["policy_status"] == "disabled"


def test_exterior_exposure_applicability_tracks_configured_room_types():
    policy_text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    policy_text = policy_text.replace(
        'front_prohibited_types = ["bathroom","attached_bathroom"]',
        'front_prohibited_types = ["living_room"]\nminimum_by_room_type = { living_room = 5.0 }',
    )
    context = create_task_context(
        parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8")),
        load_policy_toml(policy_text),
    )

    exposure = {item["id"]: item for item in get_architectural_rules(
        context, rule_ids=("EX-01",), room_types=("living_room",)
    ).data["rules"]}["EX-01"]
    front = {item["id"]: item for item in get_architectural_rules(
        context, rule_ids=("EX-02",), room_types=("living_room",)
    ).data["rules"]}["EX-02"]
    assert "living_room" in exposure["applicable_room_types"]
    assert exposure["applicability"] == "applicable"
    assert exposure["policy_settings"]["minimum_exterior_wall_length"]["living_room"] == 5.0
    assert front["applicable_room_types"] == ["living_room"]
    assert front["applicability"] == "applicable"


def test_task_context_is_task_specific_and_keeps_conditional_hallway_guidance():
    context = _context()
    data = get_task_context(context).data
    ids = {item["id"] for item in data["mandatory_requirements"]}

    assert "CI-05" in ids
    assert next(item for item in data["mandatory_requirements"] if item["id"] == "CI-05")["applicability"] == "conditional"
    assert "UT-01" not in ids
    assert "UT-01" in data["not_applicable_mandatory_rule_ids"]
    assert data["site"]["coordinate_axes"] == "x increases rightward and y is the fixed project vertical axis"
    assert data["site"]["front_orientation"] == context.requirements.front
    assert "get_task_context" in data["capability_catalogue"]
    assert "get_capabilities" not in data["capability_catalogue"]
    assert "get_opening_requirements" in data["capability_catalogue"]
    assert "get_experiment_status" in data["capability_catalogue"]
    assert "complete_experiment" in data["capability_catalogue"]
    assert data["candidate_format"] == "get_candidate_format"
    opening_design = data["resolved_mandatory_constraints"]["opening_design"]
    dimensions = opening_design["dimensions_by_role_and_kind"]
    focused = get_opening_requirements(context).data["requirements"]
    for record in focused:
        assert any(
            record["room_type"] in group["room_types"]
            and all(record.get(key) == value for key, value in group.items() if key != "room_types")
            for group in dimensions
        )
    assert len(dimensions) < len(focused)
    assert all("configured_kind_policy" not in group for group in dimensions)
    assert not any("topics" in item or "applicable_room_types" in item for item in data["mandatory_requirements"])


def test_full_and_average_requirement_contexts_keep_conditional_rules_consistent():
    for requirements_file in ("requirements.default.toml", "requirements.average.toml"):
        data = get_task_context(_context(requirements_file)).data
        hallway = next(item for item in data["mandatory_requirements"] if item["id"] == "CI-05")
        assert hallway["applicability"] == "conditional"
        assert "CI-05" not in data["not_applicable_mandatory_rule_ids"]


def test_rule_filters_keep_explicit_non_garage_required_openings_and_scope_dimensions():
    context = _context()
    required = replace(context.requirements, required_openings=(("connection", "kitchen_1"),))
    context = create_task_context(required, context.policy)

    selected = get_architectural_rules(context, rule_ids=("OP-07",), room_types=("kitchen",))
    assert [item["id"] for item in selected.data["rules"]] == ["OP-07"]
    assert get_task_context(context).data["required_openings"] == [
        {"role": "connection", "room_id": "kitchen_1", "source": "trusted_task"}
    ]
    dimensions = get_architectural_rules(context, rule_ids=("DM-02",), room_ids=("bedroom_1",)).data["rules"][0]
    assert set(dimensions["policy_settings"]["minimum_usable_width_by_room_type"]) == {"bedroom"}
    assert get_architectural_rules(context, room_ids=("bedroom_1",), room_types=("garage",)).status.value == "unavailable"


def test_opening_knowledge_limits_main_entrance_and_vehicle_owners():
    context = _context()
    main = get_opening_requirements(context, roles=("main_entrance",), kinds=("door",)).data["requirements"]
    vehicle = get_opening_requirements(context, roles=("vehicle_access",), kinds=("door",)).data["requirements"]

    assert main and {item["room_type"] for item in main} <= {"living_room", "veranda", "kitchen", "dining_room"}
    assert {item["room_type"] for item in vehicle} == {"garage"}
    rules = {item["id"]: item["description"] for item in get_architectural_rules(context).data["rules"]}
    assert "within numeric uncertainty leave the result undetermined" in rules["GE-03"]
    assert "square usable-region witness" in rules["DM-04"]
    assert "unused terminal branches" in rules["CI-07"]
    assert "other than garages and verandas" in rules["CI-01"]
