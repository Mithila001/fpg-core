"""Canonical typed V3 rule registry and its ordered stage projections."""

from __future__ import annotations

from dataclasses import dataclass


CATEGORIES = frozenset({"CT", "IN", "GE", "DM", "FP", "EX", "OP", "CI", "RE"})
APPLICABILITY_SCOPES = frozenset({
    "universal_invariant", "entire_floor_plan", "declared_room_types_or_requirements",
    "declared_room_types", "declared_room_requirements", "declared_references",
    "declared_associations", "all_room_polygons", "shared_room_boundaries",
    "declared_openings", "all_opening_intervals", "declared_opening_roles_or_types",
    "declared_opening_requirements", "declared_window_groups", "main_entrance_designations",
    "declared_room_relationships", "required_room_targets", "declared_communal_targets",
    "bedroom_and_communal_targets", "kitchen_dining_relationship", "hallway_rooms",
    "attached_bathroom_ownerships", "garage_requirements", "veranda_and_hallway_requirements", "veranda_requirements",
    "explicit_area_limit", "rooms_with_preferred_bands", "configured_room_relationships",
    "same_type_room_groups", "configured_room_types", "configured_spatial_relationships",
    "hallway_and_living_rooms", "living_room_and_indoor_area", "bathroom_and_dining_rooms",
    "declared_window_targets", "interior_pedestrian_openings", "declared_passage_relationships",
    "entrances_and_service_routes", "configured_route_relationships", "configured_room_groups",
})


@dataclass(frozen=True, slots=True)
class RuleDefinition:
    id: str
    name: str
    stage: str
    category: str
    applicability: str
    evaluator_id: str
    mandatory: bool
    required_measurements: tuple[str, ...] = ()
    architectural_conditions: tuple[str, ...] = ()
    result_behavior: str = ""
    scoring_behavior: str = ""
    configuration_parameters: tuple[str, ...] = ()
    prerequisites: tuple[str, ...] = ()


_FOUNDATIONAL = (
    ("CT-01", "Candidate contract", "contracts", "universal_invariant"),
    ("IN-01", "Requested room inventory", "inventory", "declared_room_types_or_requirements"),
    ("IN-02", "Reference integrity", "inventory", "declared_references"),
    ("IN-03", "Ensuite association integrity", "inventory", "declared_associations"),
    ("GE-01", "Room polygon validity", "spatial_analysis", "all_room_polygons"),
    ("GE-03", "Spatial occupancy integrity", "spatial_analysis", "entire_floor_plan"),
    ("GE-05", "Shared wall ownership diagnostic", "spatial_analysis", "shared_room_boundaries"),
    ("OP-01", "Opening role and kind integrity", "openings", "declared_openings"),
    ("OP-02", "Opening wall association", "openings", "declared_openings"),
    ("OP-04", "Opening interval conflicts", "openings", "all_opening_intervals"),
)
_CRITICAL = (
    ("IN-04", "Maximum ensuite ownership", "inventory", "attached_bathroom_ownerships"),
    ("GE-02", "Buildable boundary containment", "spatial_analysis", "entire_floor_plan"),
    ("GE-04", "Footprint connectivity", "spatial_analysis", "entire_floor_plan"),
    ("DM-01", "Room area compliance", "room_dimensions", "declared_room_requirements"),
    ("DM-02", "Usable room dimensions", "room_dimensions", "declared_room_types_or_requirements"),
    ("DM-03", "Garage dimensions", "room_dimensions", "garage_requirements"),
    ("DM-04", "Veranda usable region", "room_dimensions", "veranda_requirements"),
    ("FP-01", "Enclosed footprint voids", "spatial_analysis", "entire_floor_plan"),
    ("FP-02", "Inward recess limits", "spatial_analysis", "entire_floor_plan"),
    ("UT-01", "Maximum occupied area", "spatial_analysis", "explicit_area_limit"),
    ("EX-01", "Minimum exterior exposure", "spatial_analysis", "declared_room_types"),
    ("EX-02", "Front exposure restrictions", "spatial_analysis", "declared_room_types"),
    ("OP-03", "Opening width and clearance", "openings", "declared_opening_roles_or_types"),
    ("OP-05", "Private interface policy", "openings", "declared_room_relationships"),
    ("OP-06", "Main entrance policy", "openings", "main_entrance_designations"),
    ("OP-07", "Required opening provision", "openings", "declared_opening_requirements"),
    ("OP-14", "Window spacing policy", "openings", "declared_window_groups"),
    ("CI-01", "Room accessibility", "circulation", "required_room_targets"),
    ("CI-02", "Communal circulation access", "circulation", "declared_communal_targets"),
    ("CI-03", "Bathroom accessibility", "circulation", "bedroom_and_communal_targets"),
    ("CI-04", "Kitchen dining access", "circulation", "kitchen_dining_relationship"),
    ("CI-05", "Hallway clearance", "circulation", "hallway_rooms"),
)
_FUNCTIONAL = (
    ("SH-01", "Room proportions", "shape_sizing", "declared_room_types"),
    ("SH-02", "Room appendages", "shape_sizing", "declared_room_types"),
    ("SH-03", "Short wall share", "shape_sizing", "declared_room_types"),
    ("SH-04", "Usable room coverage", "shape_sizing", "declared_room_types"),
    ("SI-01", "Preferred room area", "shape_sizing", "rooms_with_preferred_bands"),
    ("SI-02", "Relative room sizing", "shape_sizing", "configured_room_relationships"),
    ("SI-03", "Room size consistency", "shape_sizing", "same_type_room_groups"),
    ("FP-03", "Footprint complexity", "footprint_utilization", "entire_floor_plan"),
    ("FP-04", "Footprint perimeter efficiency", "footprint_utilization", "entire_floor_plan"),
    ("FP-05", "Footprint recess quality", "footprint_utilization", "entire_floor_plan"),
    ("UT-02", "Hallway area efficiency", "footprint_utilization", "hallway_and_living_rooms"),
    ("UT-03", "Living area allocation", "footprint_utilization", "living_room_and_indoor_area"),
    ("EX-03", "Rear exterior exposure", "exposure_openings", "configured_room_types"),
    ("PL-01", "Front room placement", "exposure_openings", "configured_room_types"),
    ("PL-02", "Rear room placement", "exposure_openings", "configured_room_types"),
    ("EX-04", "Bathroom front setback", "exposure_openings", "configured_room_types"),
    ("EX-05", "Dining exterior exposure", "exposure_openings", "configured_room_types"),
    ("EX-06", "Service entrance rear placement", "exposure_openings", "declared_opening_roles_or_types"),
    ("OP-08", "Window provision", "exposure_openings", "declared_window_targets"),
    ("OP-09", "Opening wall preservation", "exposure_openings", "declared_openings"),
    ("OP-10", "Opening redundancy", "exposure_openings", "interior_pedestrian_openings"),
    ("OP-11", "Passage width quality", "exposure_openings", "declared_passage_relationships"),
    ("OP-12", "Entrance convenience", "exposure_openings", "entrances_and_service_routes"),
    ("CI-06", "Route efficiency", "circulation_relationships", "configured_route_relationships"),
    ("CI-07", "Unserved hallway area", "circulation_relationships", "hallway_rooms"),
    ("CI-08", "Through traffic quality", "circulation_relationships", "configured_route_relationships"),
    ("CI-09", "Service entrance route convenience", "circulation_relationships", "configured_route_relationships"),
    ("RE-01", "Kitchen dining proximity", "circulation_relationships", "kitchen_dining_relationship"),
    ("RE-02", "Room grouping", "circulation_relationships", "configured_room_groups"),
    ("RE-03", "Garage and veranda relationships", "circulation_relationships", "configured_spatial_relationships"),
)


def _category(rule_id: str) -> str:
    prefix = rule_id.split("-", 1)[0]
    if rule_id in {"GE-02", "GE-04", "UT-01"}: return "FP"
    if rule_id == "RE-01": return "CI"
    if prefix in {"SH", "SI"}: return "DM"
    if rule_id == "UT-02": return "CI"
    if rule_id == "UT-03": return "DM"
    if prefix == "PL": return "EX"
    return prefix


_PREREQUISITES = {
    "IN-04": ("IN-03",), "OP-14": ("OP-02",), "CI-01": ("OP-02",),
    "CI-02": ("OP-02",), "CI-03": ("IN-03", "OP-02"), "CI-04": ("OP-02",),
}


def _parameters(rule_id: str, stage: str, owner: str) -> tuple[str, ...]:
    if stage == "functional":
        return (f"scoring.rules.{rule_id}",)
    prefix = (f"evaluation.critical_weights.{rule_id}",) if stage == "critical" else ()
    specific = {
        "IN-01": ("inventory.room_counts",), "IN-04": ("inventory.max_ensuites_per_bedroom",),
        "GE-02": ("numeric.area_uncertainty", "numeric.distance_uncertainty"),
        "GE-03": ("numeric.area_uncertainty",), "GE-04": (), "GE-05": (), "GE-01": (),
        "FP-01": (), "FP-02": ("rules.inward_recess", "numeric.distance_uncertainty"),
        "UT-01": ("numeric.area_uncertainty",), "EX-01": ("rules.exterior_exposure",),
        "EX-02": ("rules.exterior_exposure.front_prohibited_types",),
    }
    return specific.get(rule_id, {
        "inventory": (), "spatial_analysis": (), "room_dimensions": ("room_sizes.*", "rules.room_usability.*"),
        "openings": ("openings.*", "numeric.distance_uncertainty"),
        "circulation": ("rules.circulation.*", "numeric.distance_uncertainty"), "contracts": (),
    }[owner]) + prefix



_MEASUREMENTS = {
    "contracts": ("candidate schema and typed fields",),
    "inventory": ("requested room identities, types, and ownership associations",),
    "spatial_analysis": ("validated room polygons and occupied/buildable footprint geometry",),
    "room_dimensions": ("requested area bands and shared qualifying usable regions",),
    "openings": ("validated opening roles, ownership, widths, end clearances, and spacing",),
    "circulation": ("clearance-eroded walkable regions, validated portals, and configured route facts",),
    "shape_sizing": ("shared room area, qualifying regions, residuals, and configured room relationships",),
    "footprint_utilization": ("occupied footprint perimeter, turns, recess sections, and hallway allocation",),
    "exposure_openings": ("actual exterior spans, footprint-relative placement, and shared opening geometry",),
    "circulation_relationships": ("shared navigable routes and configured spatial relationships",),
}


_RESULT_BEHAVIOR = {
    "foundational": "fail, blocked, undetermined, or error gates all architectural evaluation",
    "critical": "each applicable requirement must pass; failure blocks functional evaluation",
    "functional": "measured results contribute by configured weight; disabled and not-applicable results do not contribute",
}
_SCORING_BEHAVIOR = {
    "foundational": "unscored; gates later stages",
    "critical": "equal-weight critical satisfaction by default; any applicable failure prevents functional scoring",
    "functional": "configured rule weight within its category and configured category weight in the independent quality score",
}


RULE_REGISTRY = {
    rule_id: RuleDefinition(rule_id, name, stage, _category(rule_id), applicability, owner, mandatory,
                            _MEASUREMENTS[owner], (f"applicability:{applicability}",),
                            _RESULT_BEHAVIOR[stage], _SCORING_BEHAVIOR[stage],
                            _parameters(rule_id, stage, owner),
                            (("foundational:pass",) if stage == "critical" else ("critical:pass",) if stage == "functional" else ()) + _PREREQUISITES.get(rule_id, ()))
    for stage, rows, mandatory in (("foundational", _FOUNDATIONAL, True), ("critical", _CRITICAL, True), ("functional", _FUNCTIONAL, False))
    for rule_id, name, owner, applicability in rows
}
FOUNDATIONAL_IDS = tuple(rule_id for rule_id, item in RULE_REGISTRY.items() if item.stage == "foundational")
CRITICAL_IDS = tuple(rule_id for rule_id, item in RULE_REGISTRY.items() if item.stage == "critical")
MANDATORY = tuple(rule_id for rule_id, item in RULE_REGISTRY.items() if item.mandatory)
QUALITY_IDS = tuple(rule_id for rule_id, item in RULE_REGISTRY.items() if not item.mandatory)
OWNER = {rule_id: item.evaluator_id for rule_id, item in RULE_REGISTRY.items() if item.mandatory}
QUALITY_OWNER = {rule_id: item.evaluator_id for rule_id, item in RULE_REGISTRY.items() if not item.mandatory}

assert len(RULE_REGISTRY) == len(_FOUNDATIONAL) + len(_CRITICAL) + len(_FUNCTIONAL)
assert all(item.id == key and item.category in CATEGORIES and item.applicability in APPLICABILITY_SCOPES and item.name and item.configuration_parameters is not None and item.prerequisites is not None for key, item in RULE_REGISTRY.items())
