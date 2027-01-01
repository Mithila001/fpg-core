"""Essential task context and focused architectural knowledge capabilities."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import asdict
from types import SimpleNamespace

from ..evaluation.aggregation import QUALITY_IDS
from ..evaluation.domain import OpeningKind, OpeningRole, RoomType
from ..evaluation.engine import MANDATORY, QUALITY_REGISTRY, RULE_REGISTRY
from ..evaluation.spatial_analysis.opening_geometry import resolve_opening_policy
from .catalogue import get_capabilities
from .context import TaskContext
from .contracts import (
    CommunicationError, OpeningRequirementsData, OperationStatus, Response,
    RuleListData, TaskContextData,
)


# Descriptions explain rule intent; numeric limits are resolved from trusted Policy.
_RULES: dict[str, tuple[str, str, tuple[str, ...], tuple[str, ...]]] = {
    "CT-01": ("Candidate structure", "Candidate fields and values must satisfy the supported contract.", ("candidate",), ()),
    "IN-01": ("Required inventory", "Every required room identity and type must be present exactly once.", ("inventory",), ()),
    "IN-02": ("Valid references", "Room associations and opening owners must reference distinct existing rooms.", ("inventory",), ()),
    "IN-03": ("Room associations", "Attached bathrooms must retain their required bedroom ownership.", ("inventory", "privacy"), ("attached_bathroom", "bedroom")),
    "IN-04": ("Ensuite ownership limit", "A bedroom must not exceed the trusted maximum number of attached bathrooms.", ("inventory",), ("attached_bathroom", "bedroom")),
    "GE-01": ("Room geometry", "Each room must be one simple, positive-area, hole-free rectilinear polygon.", ("geometry",), ()),
    "GE-02": ("Buildable containment", "Room polygons and opening segments must remain within the trusted buildable polygon.", ("geometry", "site"), ()),
    "GE-03": ("Room overlap", "Room interiors must not overlap; overlaps within numeric uncertainty leave the result undetermined.", ("geometry",), ()),
    "GE-04": ("Occupied connectivity", "Occupied rooms must form one component connected by positive-length shared boundaries.", ("geometry",), ()),
    "GE-05": ("Wall ownership", "Shared wall ownership must not be ambiguous due to overlapping room interiors.", ("geometry",), ()),
    "DM-01": ("Room area", "Required rooms must satisfy their resolved trusted area bounds.", ("dimensions",), ()),
    "DM-02": ("Usable width", "Applicable room types must contain a square primary usable region meeting the configured minimum width.", ("dimensions",), ("bedroom", "bathroom", "attached_bathroom", "living_room", "kitchen", "dining_room")),
    "DM-03": ("Usable length", "Room types with a length requirement must provide configured usable length.", ("dimensions",), ("garage",)),
    "DM-04": ("Veranda and hallway clearance", "Verandas must contain a square usable-region witness meeting configured depth; auxiliary hallways must meet configured clear width.", ("dimensions", "circulation"), ("veranda", "hallway")),
    "FP-01": ("Enclosed voids", "The union of occupied rooms must not contain an enclosed unallocated void.", ("footprint",), ()),
    "FP-02": ("Inward recess", "Footprint recesses must satisfy configured width, depth, and nesting limits.", ("footprint",), ()),
    "UT-01": ("Occupied area cap", "Occupied area must not exceed an explicitly configured maximum.", ("footprint", "area"), ()),
    "EX-01": ("Exterior exposure", "Room types requiring exterior exposure must meet their configured requirement.", ("exposure",), ("bedroom", "kitchen", "bathroom", "attached_bathroom")),
    "EX-02": ("Front-facing restrictions", "Restricted room types must not have exterior wall spans on the front edge of the occupied footprint extent.", ("exposure", "front"), ("bathroom", "attached_bathroom")),
    "OP-01": ("Opening role and kind", "Opening roles, kinds, and owner counts must be compatible.", ("openings",), ()),
    "OP-02": ("Opening wall placement", "Opening segments must lie on the appropriate owner or shared wall.", ("openings", "geometry"), ()),
    "OP-03": ("Opening dimensions", "Opening width and resolved wall-end clearance must satisfy trusted policy.", ("openings", "dimensions"), ()),
    "OP-04": ("Opening spacing", "Openings must not overlap; grouped window spacing may be undetermined when groups are not identified.", ("openings",), ()),
    "OP-05": ("Privacy and ownership", "Private interfaces and attached bathroom access must use permitted ownership and closable doors.", ("openings", "privacy"), ("bedroom", "bathroom", "attached_bathroom")),
    "OP-06": ("Main entrance", "Exactly one main entrance must serve an allowed public or semi-outdoor room.", ("openings", "entrance"), ("living_room", "veranda", "kitchen", "dining_room")),
    "OP-07": ("Required openings", "Trusted required openings and garage vehicle access must be present.", ("openings",), ("garage",)),
    "OP-14": ("Window spacing", "Applicable windows must satisfy trusted spacing policy; missing group identity remains inconclusive.", ("openings",), ("window",)),
    "CI-01": ("Circulation connectivity", "Required rooms other than garages and verandas must be reachable from the main entrance through clearance-aware pedestrian portals and admit a walkable region.", ("circulation",), ()),
    "CI-02": ("Circulation privacy", "The main entrance must reach living rooms, kitchens, dining rooms, and common bathrooms without prohibited private intermediate rooms.", ("circulation", "privacy"), ("living_room", "kitchen", "dining_room", "bathroom", "bedroom", "attached_bathroom")),
    "CI-03": ("Functional accessibility", "Each bedroom must reach an eligible common bathroom; living rooms, kitchens, and dining rooms must reach a common bathroom without crossing private rooms. Attached-bathroom routes follow the evaluator's trusted association rules.", ("circulation", "accessibility"), ("bedroom", "attached_bathroom", "bathroom", "living_room", "kitchen", "dining_room")),
    "CI-04": ("Kitchen and dining access", "Kitchen and dining rooms must have a clearance-aware portal route that avoids private intermediate rooms.", ("circulation", "accessibility"), ("kitchen", "dining_room")),
    "CI-05": ("Hallway clearance", "Auxiliary hallway clearance must satisfy the trusted configured minimum.", ("circulation", "dimensions"), ("hallway",)),
    "SH-01": ("Room aspect", "Prefer configured room aspect proportions.", ("shape",), ()),
    "SH-02": ("Usable room shape", "Prefer balanced usable regions and limited residual wings.", ("shape",), ()),
    "SH-03": ("Short wall segments", "Diagnostic measurement only; trusted policy requires zero scoring weight.", ("shape",), ()),
    "SH-04": ("Usable coverage", "Prefer room shapes with larger usable rectangular coverage.", ("shape", "dimensions"), ()),
    "SI-01": ("Area preference", "Prefer requested room areas near configured preferred bands when present.", ("area",), ()),
    "SI-02": ("Relative room sizing", "Prefer configured relative area relationships between room types.", ("area", "relationships"), ()),
    "SI-03": ("Room size spread", "Prefer configured size spread among comparable rooms.", ("area", "relationships"), ()),
    "FP-03": ("Footprint turns", "Prefer simpler occupied footprint outlines.", ("footprint",), ()),
    "FP-04": ("Footprint compactness", "Prefer a compact footprint relative to its area.", ("footprint",), ()),
    "FP-05": ("Footprint recess severity", "Prefer shallower and smaller footprint recesses.", ("footprint",), ()),
    "UT-02": ("Hallway area", "Prefer an efficient hallway area share of relevant indoor allocated area.", ("area", "circulation"), ("hallway",)),
    "UT-03": ("Living area allocation", "Prefer configured living-room area allocation and balance.", ("area", "relationships"), ("living_room",)),
    "EX-03": ("Rear service exposure", "Prefer rear exterior exposure for configured service room types.", ("exposure",), ("kitchen", "hallway")),
    "PL-01": ("Room setback", "Prefer configured setbacks for applicable public and semi-outdoor rooms.", ("placement",), ("living_room", "veranda", "garage")),
    "PL-02": ("Rear room distribution", "Prefer configured room distribution toward the rear of occupied extent.", ("placement",), ()),
    "EX-04": ("Bathroom front setback", "Prefer configured front setback for applicable bathroom types.", ("placement",), ("bathroom", "attached_bathroom")),
    "EX-05": ("Dining exterior exposure", "Prefer configured continuous exterior exposure for dining rooms.", ("exposure",), ("dining_room",)),
    "EX-06": ("Service entrance rear placement", "Prefer configured secondary entrances aligned with the rear occupied boundary.", ("placement", "entrance"), ("secondary_entrance",)),
    "OP-08": ("Window exposure", "Prefer configured total window exposure for applicable room types.", ("openings", "exposure"), ("bedroom", "living_room", "kitchen", "dining_room", "hallway", "bathroom", "attached_bathroom")),
    "OP-09": ("Opening placement", "Prefer configured opening end clearances and remaining wall area.", ("openings",), ()),
    "OP-10": ("Opening redundancy", "Retired scoring rule: alternative usefulness of redundant interior openings is not reliably established.", ("openings", "circulation"), ()),
    "OP-11": ("Passage width", "Prefer configured communal passage widths.", ("openings", "circulation"), ("living_room", "kitchen", "dining_room")),
    "OP-12": ("Entrance positioning", "Prefer a main entrance positioned near the front occupied extent.", ("openings", "entrance"), ("main_entrance",)),
    "CI-06": ("Route convenience", "Prefer short routes and limited detours for configured room relationships.", ("circulation", "relationships"), ()),
    "CI-07": ("Unused hallway branches", "Prefer hallway layouts with fewer unused terminal branches and less unserved hallway area.", ("circulation",), ("hallway",)),
    "CI-08": ("Intermediate room quality", "Prefer routes through lower-penalty intermediate room types.", ("circulation", "privacy"), ()),
    "CI-09": ("Service entrance route convenience", "Prefer a short clearance-aware route from an eligible service entrance to the kitchen.", ("circulation", "entrance"), ("secondary_entrance", "kitchen")),
    "RE-01": ("Kitchen and dining proximity", "Retired scoring rule: kitchen-dining access is evaluated by configured circulation routes.", ("relationships",), ("kitchen", "dining_room")),
    "RE-02": ("Bedroom and communal separation", "Prefer configured separation between bedroom and communal regions.", ("relationships",), ("bedroom",)),
    "RE-03": ("Service relationships", "Prefer configured proximity for veranda, garage, living room, and kitchen relationships.", ("relationships",), ("veranda", "garage", "living_room", "kitchen")),
}
assert set(_RULES) == set(MANDATORY) | set(QUALITY_IDS)


def get_task_context(context: TaskContext) -> Response[TaskContextData]:
    """Return essential resolved site, room, mandatory, and quality guidance."""
    req, policy = context.requirements, context.policy
    polygon = [(point.x, point.y) for point in req.buildable.vertices]
    xs, ys = [point.x for point in req.buildable.vertices], [point.y for point in req.buildable.vertices]
    min_x, min_y, max_x, max_y = min(xs), min(ys), max(xs), max(ys)
    doubled_area = sum(
        point.x * req.buildable.vertices[(index + 1) % len(req.buildable.vertices)].y
        - req.buildable.vertices[(index + 1) % len(req.buildable.vertices)].x * point.y
        for index, point in enumerate(req.buildable.vertices)
    )
    grouped: dict[tuple, list[str]] = defaultdict(list)
    for room in req.rooms:
        settings = policy.data["room_sizes"][room.type.value]
        limits = settings[room.size]
        dimensions = tuple(sorted((key, value) for key, value in settings.items() if key.startswith("min_usable_")))
        key = (room.type.value, room.size, limits["min_area"], limits["max_area"], dimensions, room.attached_to)
        grouped[key].append(room.id)
    inventory = [
        {"room_ids": sorted(ids), "type": key[0], "size_category": key[1], "min_area": key[2],
         "max_area": key[3], "minimum_usable_dimensions": dict(key[4]), "attached_to": key[5]}
        for key, ids in grouped.items()
    ]
    inventory.sort(key=lambda item: item["room_ids"][0])
    site = {
        "buildable_polygon": polygon,
        "front": req.front,
        "coordinate_axes": "x increases rightward and y is the fixed project vertical axis",
        "front_orientation": req.front,
        "length_unit": "project units",
        "area_unit": "square project units",
        "project_units_per_meter": policy.data["project_units_per_meter"],
        "bounding_dimensions": {"width": max_x - min_x, "length": max_y - min_y},
        "buildable_area": abs(doubled_area) / 2,
    }
    if req.max_occupied_area is not None:
        site["maximum_occupied_area"] = req.max_occupied_area
    opening_groups: dict[tuple, list[str]] = {}
    opening_fields = ("role", "kind", "min_width", "max_width", "min_end_clearance", "required_kind")
    for opening in get_opening_requirements(context).data["requirements"]:
        key = tuple(opening.get(field) for field in opening_fields)
        opening_groups.setdefault(key, []).append(opening["room_type"])
    data = {
        "site": site,
        "required_rooms": inventory,
        "auxiliary_rooms": {
            "permitted_types": list(policy.data["inventory"].get("auxiliary_room_types", ())),
            "hallway_required_inventory": False,
            "hallway_clear_width": policy.data["rules"]["circulation"]["hallway_clear_width"],
        },
        "mandatory_requirements": _compact_rule_summary(context, True),
        "not_applicable_mandatory_rule_ids": [
            rule_id for rule_id in MANDATORY
            if _task_applicability(context, rule_id, _RULES[rule_id][3]) == "not_applicable"
        ],
        "required_openings": [
            {"role": role, "room_id": room_id, "source": "trusted_task"}
            for role, room_id in req.required_openings
        ],
        "resolved_mandatory_constraints": {
            "inward_recess": dict(policy.data["rules"]["inward_recess"]),
            "exterior_exposure": dict(policy.data["rules"]["exterior_exposure"]),
            "circulation": {
                "pedestrian_footprint_width": policy.data["rules"]["circulation"]["pedestrian_footprint_width"],
                "hallway_clear_width": policy.data["rules"]["circulation"]["hallway_clear_width"],
                "private_intermediate_types": list(policy.data["rules"]["circulation"]["private_intermediate_types"]),
            },
            "opening_design": {
                "dimensions_by_role_and_kind": [
                    {**{field: value for field, value in zip(opening_fields, key, strict=True)
                         if value is not None}, "room_types": room_types}
                    for key, room_types in opening_groups.items()
                ],
                "placement": "Connections join two owners on a shared wall. Other openings have one owner on an exterior wall.",
                "living_veranda_daylight_exception": policy.data["openings"]["daylight"].get(
                    "allow_living_veranda_interface", False,
                ),
            },
            "opening_requirements_capability": "get_opening_requirements",
        },
        "quality_preferences": _compact_rule_summary(context, False),
        "disabled_quality_preferences": _disabled_quality_ids(context),
        "capability_catalogue": [
            "start_experiment",
            *(capability.id for capability in get_capabilities()),
            "get_experiment_status",
            "complete_experiment",
            "terminate_experiment",
        ],
        "candidate_format": "get_candidate_format",
        "distinction": "This response already contains the essential trusted task and required openings. Available capability IDs are listed in capability_catalogue. Use get_architectural_rules, get_quality_preferences, get_candidate_format, get_area_budget, get_room_dimensions, or get_opening_requirements for focused additional information. Foundational rules gate later evaluation; applicable critical rules gate architectural acceptance; functional rules produce raw functional quality. quality.score and evaluation.raw_functional_score are that raw quality score; evaluation.final_score is the combined score from critical satisfaction and functional quality. Use acceptance_status to determine architectural acceptability because a functional score cannot override failed mandatory requirements. Stage statuses show skipped, blocked, unavailable, and measured results without treating them as zero. Diagnostic and retired rules may produce measurements without contributing score.",
    }
    return Response("get_task_context", context.id, OperationStatus.OK, data)


def get_architectural_rules(
    context: TaskContext, *, rule_ids: Iterable[str] = (), topics: Iterable[str] = (),
    room_ids: Iterable[str] = (), room_types: Iterable[str] = (), classification: str | None = None,
) -> Response[RuleListData]:
    """Return registered rules selected by stable ID or architectural topic."""
    selectors = []
    for field, values in (("rule_ids", rule_ids), ("topics", topics), ("room_ids", room_ids), ("room_types", room_types)):
        parsed = _selector_values("get_architectural_rules", context, field, values)
        if isinstance(parsed, Response):
            return parsed
        selectors.append(parsed)
    ids, selected_topics, selected_rooms, types = selectors
    if classification is not None and (
        not isinstance(classification, str) or classification not in {"mandatory", "quality"}
    ):
        return _invalid("get_architectural_rules", context, "classification", "classification must be mandatory or quality")
    if ids - set(RULE_REGISTRY) - set(QUALITY_REGISTRY):
        return _invalid("get_architectural_rules", context, "rule_ids", "one or more rule IDs are not registered")
    known_types = {room_type.value for room_type in RoomType}
    if types - known_types:
        return _invalid("get_architectural_rules", context, "room_types", "one or more room types are not in this task")
    known_rooms = {room.id for room in context.requirements.rooms}
    if selected_rooms - known_rooms:
        return _invalid("get_architectural_rules", context, "room_ids", "one or more room IDs are not in this task")
    allowed_topics = {topic for _, _, rule_topics, _ in _RULES.values() for topic in rule_topics}
    if selected_topics - allowed_topics:
        return _invalid("get_architectural_rules", context, "topics", "one or more architectural topics are unsupported")
    selected_room_types = {
        room.type.value for room in context.requirements.rooms
        if (not selected_rooms or room.id in selected_rooms)
        and (not types or room.type.value in types)
    }
    if selected_rooms and types and not selected_room_types:
        return Response("get_architectural_rules", context.id, OperationStatus.UNAVAILABLE,
                        {"rules": []}, limitations=("The selected room IDs and room types do not identify a common room.",))
    rules = []
    pairs = [(item, True) for item in MANDATORY] + [(item, False) for item in QUALITY_IDS]
    for rule_id, mandatory in pairs:
        rule_class = "mandatory" if mandatory else "quality"
        if classification and classification != rule_class:
            continue
        title, description, rule_topics, applicable_types = _RULES[rule_id]
        if ids and rule_id not in ids:
            continue
        if selected_topics and not selected_topics.intersection(rule_topics):
            continue
        applicable_types = _rule_room_types(context, rule_id)
        if (selected_rooms or types) and applicable_types and not selected_room_types.intersection(applicable_types):
            if not (rule_id == "OP-07" and _required_opening_applies(context, selected_rooms, types)):
                continue
        if selected_rooms and types and not selected_room_types and applicable_types:
            continue
        enabled = mandatory or context.policy.data["scoring"]["rules"][rule_id]["enabled"]
        applicability = "disabled" if not enabled else _task_applicability(context, rule_id, applicable_types)
        definition = RULE_REGISTRY[rule_id]
        entry = {"id": rule_id, "classification": rule_class,
                 "stage": definition.stage, "scoring_behavior": definition.scoring_behavior,
                 "title": title,
                 "description": description, "topics": list(rule_topics),
                 "applicable_room_types": list(applicable_types),
                 "policy_status": "enabled" if enabled else "disabled",
                 "applicability": applicability}
        settings = _resolved_rule_settings(context, rule_id, selected_rooms, types)
        if settings:
            entry["policy_settings"] = settings
        rules.append(entry)
    if ids and ids - {rule["id"] for rule in rules}:
        return Response("get_architectural_rules", context.id, OperationStatus.UNAVAILABLE,
                        {"rules": rules}, limitations=("Some requested rules did not match the other selectors.",))
    if not rules:
        return Response("get_architectural_rules", context.id, OperationStatus.UNAVAILABLE,
                        {"rules": []}, limitations=("No registered rule matches the supplied selectors.",))
    return Response("get_architectural_rules", context.id, OperationStatus.OK, {"rules": rules})


def get_quality_preferences(
    context: TaskContext, *, topics: Iterable[str] = (), room_ids: Iterable[str] = (),
    room_types: Iterable[str] = (),
) -> Response[RuleListData]:
    """Return enabled quality rules using the same applicability filters as rule retrieval."""
    response = get_architectural_rules(context, topics=topics, room_ids=room_ids,
                                       room_types=room_types, classification="quality")
    data = response.data
    if data is not None:
        data = {"rules": [item for item in data["rules"]
                          if item["policy_status"] == "enabled" and item["applicability"] == "applicable"]}
    status = response.status
    if status == OperationStatus.OK and not data["rules"]:
        status = OperationStatus.UNAVAILABLE
    return Response("get_quality_preferences", context.id, status, data,
                    response.limitations, response.error)


def get_opening_requirements(
    context: TaskContext, *, roles: Iterable[str] = (), kinds: Iterable[str] = (),
    room_types: Iterable[str] = (), detail: str = "compact",
) -> Response[OpeningRequirementsData]:
    """Resolve applicable opening constraints from the trusted current policy."""
    selectors = []
    for field, values in (("roles", roles), ("kinds", kinds), ("room_types", room_types)):
        parsed = _selector_values("get_opening_requirements", context, field, values)
        if isinstance(parsed, Response):
            return parsed
        selectors.append(parsed)
    role_values, kind_values, type_values = selectors
    supported_roles = {item.value for item in OpeningRole}
    supported_kinds = {item.value for item in OpeningKind}
    supported_types = {item.value for item in RoomType}
    for field, supplied, supported in (("roles", role_values, supported_roles), ("kinds", kind_values, supported_kinds), ("room_types", type_values, supported_types)):
        if supplied - supported:
            return _invalid("get_opening_requirements", context, field, f"unsupported {field.replace('_', ' ')} selector")
    if not isinstance(detail, str) or detail not in {"compact", "detailed"}:
        return _invalid("get_opening_requirements", context, "detail", "detail must be compact or detailed")
    policy = context.policy.data["openings"]
    output = []
    all_roles = sorted(role_values or supported_roles)
    all_kinds = sorted(kind_values or supported_kinds)
    default_types = {room.type.value for room in context.requirements.rooms} | {"hallway"}
    candidate_types = sorted(type_values or default_types)
    for role in all_roles:
        for kind in all_kinds:
            for room_type in candidate_types:
                if not _role_kind_supported(role, kind, room_type, policy):
                    continue
                owner_ids = ("owner", "owner_2") if role == "connection" else ("owner",)
                opening = SimpleNamespace(role=OpeningRole(role), kind=OpeningKind(kind), rooms=owner_ids)
                owner_types = {owner: SimpleNamespace(type=RoomType(room_type)) for owner in owner_ids}
                table = resolve_opening_policy(opening, owner_types, context.policy)
                if table is None:
                    continue
                minimum, maximum = table["min_width"], table.get("max_width")
                end = table["min_end_clearance"]
                table_key = (role if role in {"main_entrance", "secondary_entrance", "vehicle_access"}
                             else "window" if kind == "window" else "passage" if kind == "passage"
                             else "interior_door")
                record = {"role": role, "kind": kind, "room_type": room_type,
                          "min_width": minimum, "min_end_clearance": end,
                          "owner_count": 2 if role == "connection" else 1,
                          "wall_relationship": "shared wall" if role == "connection" else "exterior wall"}
                if maximum is not None:
                    record["max_width"] = maximum
                if kind == "passage":
                    record["configured_kind_policy"] = {
                        "table": "passage",
                        **{key: policy["passage"][key]
                           for key in ("min_width", "max_width", "min_end_clearance")
                           if key in policy["passage"]},
                        "evaluated_by_runtime": table_key == "passage",
                    }
                if kind == "window":
                    record["wall_relationship"] = "exterior wall; living_room-veranda daylight interface is also permitted when trusted policy enables it"
                if role == "connection" and room_type in policy["privacy"]["closable_interface_types"]:
                    record["required_kind"] = "door"
                if role == "daylight" and policy["daylight"].get("allow_living_veranda_interface", False):
                    record["owner_count"] = [1, 2] if room_type in {"living_room", "veranda"} else 1
                    if room_type in {"living_room", "veranda"}:
                        record["two_owner_exception"] = ["living_room", "veranda"]
                if kind == "window":
                    record["window_spacing_min"] = policy["spacing"]["window_spacing_min"]
                    record["grouped_window_spacing_exception"] = policy["spacing"]["allow_grouped_window_spacing_exception"]
                if role == "vehicle_access":
                    record["owner_type"] = "garage"
                if detail == "detailed":
                    record["resolution"] = ("window policy with the strictest configured owner room-type threshold" if kind == "window"
                                            else f"trusted policy table {table_key}; entrance role tables take precedence, then opening kind selects passage or interior-door policy")
                    quality = context.policy.data["scoring"]["rules"]
                    if kind == "window":
                        preference_key = "bathroom_window" if room_type in {"bathroom", "attached_bathroom"} else "window"
                    elif kind == "passage":
                        preference_key = "passage"
                    elif role in {"main_entrance", "secondary_entrance"}:
                        preference_key = role
                    elif room_type in {"bathroom", "attached_bathroom"}:
                        preference_key = "bathroom_door"
                    else:
                        preference_key = "interior_door"
                    preferences = {
                        "preferred_total_window_width": quality["OP-08"].get("preferred_total_window_width", {}).get(room_type),
                        "preferred_end_clearance": quality["OP-09"].get("preferred_end_clearance", {}).get(preference_key),
                    }
                    preferences = {key: value for key, value in preferences.items() if value is not None}
                    if preferences:
                        record["quality_preferences"] = preferences
                output.append(record)
    return Response(
        "get_opening_requirements", context.id,
        OperationStatus.OK if output else OperationStatus.UNAVAILABLE,
        {"requirements": output},
        limitations=(
            "An opening is not guaranteed to fit a wall until candidate geometry is analyzed.",
            "Runtime width and clearance policy is selected by role; windows use window policy with the strictest configured owner room-type override.",
            "For OP-03, runtime measures actual endpoint clearance on every matched owner wall run and applies the smallest measured clearance; collinear runs are measured independently.",
            "For non-window openings, main, secondary, and vehicle entrance roles select their role table first; otherwise passage and door kinds select their own tables. Windows use window policy and the strictest configured owner-type override.",
        ),
    )


def _role_kind_supported(role: str, kind: str, room_type: str, policy: dict) -> bool:
    if role == "connection":
        return kind != "window" and (kind == "door" or room_type not in policy["privacy"]["closable_interface_types"])
    if role == "daylight":
        return kind == "window"
    if role == "secondary_entrance":
        return kind == "door"
    if role == "main_entrance":
        return kind in {"door", "passage"} and room_type in policy["main_entrance"]["eligible_room_types"]
    if role == "vehicle_access":
        return kind in {"door", "passage"} and room_type == "garage"
    return False


def _resolved_rule_settings(
    context: TaskContext, rule_id: str, room_ids: set[str], room_types: set[str],
) -> dict:
    policy = context.policy.data
    requirements = context.requirements
    selected = [room for room in requirements.rooms
                if (not room_ids or room.id in room_ids)
                and (not room_types or room.type.value in room_types)]
    if not room_ids and not room_types:
        selected = list(requirements.rooms)
    if rule_id == "DM-01":
        return {"required_room_bounds": [
            {"room_id": room.id, "room_type": room.type.value, "size_category": room.size,
             "min_area": policy["room_sizes"][room.type.value][room.size]["min_area"],
             "max_area": policy["room_sizes"][room.type.value][room.size]["max_area"]}
            for room in selected
        ]}
    if rule_id == "DM-02":
        selected_types = room_types or {room.type.value for room in selected}
        return {"minimum_usable_width_by_room_type": {
            kind.value: policy["room_sizes"][kind.value]["min_usable_width"]
            for kind in RoomType
            if kind.value in policy["room_sizes"]
            and "min_usable_width" in policy["room_sizes"][kind.value]
            and (not selected_types or kind.value in selected_types)
        }}
    if rule_id == "DM-03":
        return {"garage_dimensions": {key: policy["room_sizes"]["garage"][key]
                                      for key in ("min_usable_width", "min_usable_length")}}
    if rule_id == "DM-04":
        return {
            "veranda_dimensions": {key: policy["room_sizes"]["veranda"][key]
                                   for key in ("min_usable_depth", "min_usable_breadth")},
            "hallway_clear_width": policy["rules"]["circulation"]["hallway_clear_width"],
        }
    if rule_id == "GE-02":
        return {"area_uncertainty": policy["numeric"]["area_uncertainty"],
                "distance_uncertainty": policy["numeric"]["distance_uncertainty"]}
    if rule_id == "GE-03":
        return {"area_uncertainty": policy["numeric"]["area_uncertainty"]}
    if rule_id == "FP-02":
        return dict(policy["rules"]["inward_recess"])
    if rule_id == "UT-01":
        if requirements.max_occupied_area is not None:
            return {"maximum_occupied_area": requirements.max_occupied_area}
        return {}
    if rule_id == "IN-04":
        return {"max_ensuites_per_bedroom": policy["inventory"]["max_ensuites_per_bedroom"]}
    if rule_id == "EX-01":
        exposure = policy["rules"]["exterior_exposure"]
        thresholds = {
            room_type: exposure[f"{room_type}_min_length"]
            for room_type in ("bedroom", "kitchen", "bathroom", "attached_bathroom")
        }
        thresholds.update(exposure.get("minimum_by_room_type", {}))
        applicable_types = {room.type.value for room in selected}
        return {"minimum_exterior_wall_length": {
            kind: length for kind, length in thresholds.items() if kind in applicable_types
        }}
    if rule_id == "EX-02":
        return {"front_prohibited_types": list(policy["rules"]["exterior_exposure"]["front_prohibited_types"]),
                "front_orientation": requirements.front}
    if rule_id in {"CI-01", "CI-02", "CI-03", "CI-04"}:
        settings = policy["rules"]["circulation"]
        resolved = {
            "route_requirements": [
                asdict(requirement) for requirement in context.policy.route_requirements
                if requirement.rule_id == rule_id
            ],
        }
        if rule_id in {"CI-01", "CI-04"}:
            resolved["pedestrian_footprint_width"] = settings["pedestrian_footprint_width"]
        if rule_id in {"CI-02", "CI-03", "CI-04"}:
            resolved["private_intermediate_types"] = list(settings["private_intermediate_types"])
        return resolved
    if rule_id == "CI-05":
        return {"hallway_clear_width": policy["rules"]["circulation"]["hallway_clear_width"]}
    if rule_id == "OP-03":
        opening_policy = policy["openings"]
        return {
            "opening_policy_by_role": {
                role: {key: value for key, value in opening_policy[role].items()
                       if key in {"min_width", "max_width", "min_end_clearance"}}
                for role in ("interior_door", "passage", "main_entrance", "secondary_entrance", "vehicle_access", "window")
            },
            "window_overrides_by_room_type": {
                room_type.value: {key: value for key, value in opening_policy["window"][room_type.value].items()
                                  if key in {"min_width", "min_end_clearance"}}
                for room_type in RoomType
                if room_type.value in opening_policy["window"]
            },
        }
    if rule_id == "OP-04":
        return dict(policy["openings"]["spacing"])
    if rule_id == "OP-05":
        return {"closable_interface_types": list(policy["openings"]["privacy"]["closable_interface_types"])}
    if rule_id == "OP-07":
        return {"required_openings": list(requirements.required_openings),
                "garage_requires_vehicle_access": any(room.type == RoomType.GARAGE for room in requirements.rooms)}
    if rule_id in QUALITY_REGISTRY:
        return _quality_preference_values(policy["scoring"]["rules"][rule_id])
    return {}


def _quality_preference_values(settings: dict) -> dict:
    """Expose trusted preferred values while omitting score weights and formulas."""
    result = {}
    for key, value in settings.items():
        if key.startswith("preferred"):
            result[key] = value
        elif key == "relations":
            result[key] = {
                name: {field: relation[field] for field in ("compared_type", "reference_type", "min_ratio", "max_ratio") if field in relation}
                for name, relation in value.items()
            }
        elif isinstance(value, Mapping):
            nested = _quality_preference_values(value)
            if nested:
                result[key] = nested
    return result


def _compact_rule_summary(context: TaskContext, mandatory: bool) -> list[dict]:
    ids = MANDATORY if mandatory else QUALITY_IDS
    result = []
    for rule_id in ids:
        title, description, _, _ = _RULES[rule_id]
        room_types = _rule_room_types(context, rule_id)
        applicability = _task_applicability(context, rule_id, room_types)
        if not mandatory and not context.policy.data["scoring"]["rules"][rule_id]["enabled"]:
            continue
        if applicability == "not_applicable":
            continue
        result.append({"id": rule_id, "stage": RULE_REGISTRY[rule_id].stage,
                       "title": title, "description": description,
                       "applicability": applicability})
    return result


def _disabled_quality_ids(context: TaskContext) -> list[str]:
    rooms = {room.type.value for room in context.requirements.rooms}
    return [rule_id for rule_id in QUALITY_IDS
            if not context.policy.data["scoring"]["rules"][rule_id]["enabled"]
            and (not _RULES[rule_id][3] or rooms.intersection(_RULES[rule_id][3]))]


def _task_applicability(context: TaskContext, rule_id: str, room_types: tuple[str, ...]) -> str:
    rooms = {room.type.value for room in context.requirements.rooms}
    room_types = _rule_room_types(context, rule_id)
    if rule_id == "UT-01":
        return "applicable" if context.requirements.max_occupied_area is not None else "not_applicable"
    if rule_id == "DM-02":
        return "applicable" if rooms.intersection(room_types) else "not_applicable"
    if rule_id == "DM-03":
        return "applicable" if "garage" in rooms else "not_applicable"
    if rule_id == "DM-04":
        return "applicable" if "veranda" in rooms else "conditional"
    if rule_id == "EX-01":
        return "applicable" if rooms.intersection(room_types) else "not_applicable"
    if rule_id == "EX-02":
        return "applicable" if rooms.intersection(room_types) else "not_applicable"
    if rule_id == "OP-05":
        return "applicable" if rooms.intersection(room_types) else "not_applicable"
    if rule_id == "OP-07":
        return "applicable" if context.requirements.required_openings or "garage" in rooms else "conditional"
    if rule_id == "CI-01":
        return "applicable" if rooms - {"garage", "veranda"} else "not_applicable"
    if rule_id == "CI-02":
        return "applicable" if rooms.intersection(room_types) else "not_applicable"
    if rule_id == "CI-03":
        return "applicable" if rooms.intersection(room_types) else "not_applicable"
    if rule_id == "CI-04":
        return "applicable" if rooms.intersection(room_types) else "not_applicable"
    if rule_id == "CI-05":
        return "conditional"
    if room_types and not rooms.intersection(room_types):
        return "not_applicable"
    return "applicable"


def _rule_room_types(context: TaskContext, rule_id: str) -> tuple[str, ...]:
    if rule_id == "EX-01":
        exposure = context.policy.data["rules"]["exterior_exposure"]
        types = {"bedroom", "kitchen", "bathroom", "attached_bathroom"}
        types.update(exposure.get("minimum_by_room_type", {}))
        return tuple(sorted(types))
    if rule_id == "EX-02":
        return tuple(context.policy.data["rules"]["exterior_exposure"]["front_prohibited_types"])
    return _RULES[rule_id][3]


def _required_opening_applies(context: TaskContext, room_ids: set[str], room_types: set[str]) -> bool:
    rooms = {room.id: room.type.value for room in context.requirements.rooms}
    for _role, room_id in context.requirements.required_openings:
        if room_ids and room_id not in room_ids:
            continue
        if room_types and rooms.get(room_id) not in room_types:
            continue
        return True
    return False


def _invalid(capability: str, context: TaskContext, field: str, message: str) -> Response[dict]:
    return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                    error=CommunicationError("INVALID_SELECTOR", message, (field,)))


def _selector_values(capability: str, context: TaskContext, field: str, values) -> set[str] | Response:
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Iterable):
        return _invalid(capability, context, field, f"{field} must be a sequence of strings")
    selected = []
    try:
        for value in values:
            if len(selected) >= 256:
                return Response(
                    capability, context.id, OperationStatus.RESOURCE_LIMIT,
                    error=CommunicationError("selector_limit", f"{field} may contain at most 256 values", (field,)),
                )
            if not isinstance(value, str) or not value:
                return _invalid(capability, context, field, f"{field} values must be nonempty strings")
            selected.append(value)
    except Exception:
        return _invalid(capability, context, field, f"{field} must be a readable sequence of strings")
    return set(selected)
