from copy import deepcopy

import pytest

from fpg_core import (
    BuildableSpaceConfig,
    FpgCoreConfig,
    available_requirement_presets,
    configuration_to_document,
    create_default_fpg_core_config,
    decode_configuration_document,
    decode_fpg_core_config,
    decode_fpg_core_config_snapshot,
    decode_requirement_document,
    default_fpg_core_config_document,
    default_generation_document,
    requirement_document,
    requirement_preset,
)
from fpg_core.candidate_circulation import (
    CandidateCirculationConfig,
    RoutingCostProfile,
)
from fpg_core.candidate_scoring.exceptions import (
    ScoringConfigurationError as CandidateScoringConfigurationError,
)
from fpg_core.candidate_search import CandidateSearchConfig
from fpg_core.domain import (
    CirculationRouteRule,
    CirculationTrafficClass,
    DestinationSelection,
    LandSide,
    RoadType,
    RoomType,
    SetbackCalculationMode,
    SetbackProfile,
    UsableLandConstraints,
    ValidationLimits,
)
from fpg_core.floor_plan_post_processing import (
    ConfigurationError as PostProcessingConfigurationError,
)
from fpg_core.floor_plan_scoring import (
    ScoringConfigurationError as FloorPlanScoringConfigurationError,
)
from fpg_core.floor_plan_solver.profiles import ProfileCatalog


def _buildable_space():
    return BuildableSpaceConfig(
        active_profile=SetbackProfile(
            "consumer", "active", "test", SetbackCalculationMode.BASE_PLUS_ROAD_ADJUSTMENT,
            {side: 0 for side in LandSide},
            {RoadType.MAIN_ROAD: {LandSide.FRONT: 0}},
        ),
        usable_land_constraints=UsableLandConstraints(80, 80, 1, 100),
        validation_limits=ValidationLimits(4, 32, 100_000),
    )


def test_default_documents_are_independent_and_decode_custom_settings():
    first = default_generation_document()
    second = default_generation_document()
    first["preprocessing"]["room_count_rules"][0]["maximum"] = 2
    assert second["preprocessing"]["room_count_rules"][0]["maximum"] != 2

    second["candidate_search"] = {"trial_count": 17}
    config = decode_fpg_core_config(second, buildable_space=_buildable_space())
    assert config.candidate_search.trial_count == 17


def test_typed_aggregate_defaults_keep_constraint_settings_immutable():
    first = create_default_fpg_core_config(_buildable_space())
    second = create_default_fpg_core_config(_buildable_space())
    with pytest.raises(TypeError):
        first.floor_plan_solver.initial.hard_constraints[0].settings["consumer_marker"] = 1
    assert "consumer_marker" not in second.floor_plan_solver.initial.hard_constraints[0].settings


def test_complete_aggregate_snapshot_round_trips_customized_feature_settings():
    document = default_fpg_core_config_document(_buildable_space())
    assert set(document) == {
        "schema_version", "project_units_per_meter", "buildable_space",
        "preprocessing", "candidate_search", "candidate_scoring",
        "floor_plan_solver", "post_processing", "openings", "floor_plan_scoring",
        "candidate_circulation", "floor_plan_quantities", "ventilation",
        "ventilation_solver", "ventilation_metrics", "wall_analysis",
    }
    assert document["candidate_circulation"] is None
    document["candidate_search"]["trial_count"] = 37
    document["candidate_scoring"]["evaluator_rules"][0]["settings"][
        "zone_config"
    ]["falloff_multiplier"] = 2.25
    document["candidate_scoring"]["evaluator_rules"][0]["settings"]["extra"] = {
        "nested": [False, 2.5, None],
    }
    traffic = next(
        rule for rule in document["floor_plan_scoring"]["evaluators"]
        if rule["key"] == "architectural_floor_traffic_quality"
    )
    traffic["weight"] = 14.0

    decoded = decode_fpg_core_config_snapshot(document)
    assert decoded.candidate_search.trial_count == 37
    zone_rule = decoded.candidate_scoring.evaluator_rules[0]
    assert zone_rule.settings["zone_config"].falloff_multiplier == 2.25
    decoded_traffic = next(
        rule for rule in decoded.floor_plan_scoring.evaluators
        if rule.key == traffic["key"]
    )
    assert decoded_traffic.enabled
    assert decoded_traffic.weight == 14.0
    assert decode_fpg_core_config(document) == decoded
    assert decode_configuration_document(FpgCoreConfig, document) == decoded
    assert configuration_to_document(decoded) == document

    circulation = CandidateCirculationConfig(
        costs=RoutingCostProfile(1, 2, 3, 4, 5),
        route_rules=(
            CirculationRouteRule(
                id=1,
                name="bedroom-to-living",
                source_room_type=RoomType.BEDROOM,
                destination_room_type=RoomType.LIVING_ROOM,
                destination_selection=DestinationSelection.ALL_MATCHING,
                traffic_class=CirculationTrafficClass.PRIVATE,
                allowed_transit_room_types=(RoomType.HALLWAY,),
                importance_weight=1.0,
            ),
        ),
        always_traversable_room_types=(RoomType.LIVING_ROOM,),
        max_routing_passes=4,
    )
    circulation_document = default_fpg_core_config_document(
        _buildable_space(), candidate_circulation=circulation
    )
    restored = decode_fpg_core_config_snapshot(circulation_document)
    assert restored.candidate_circulation == circulation


def test_aggregate_default_snapshot_is_fresh_and_matches_recommended_scoring():
    first = default_fpg_core_config_document(_buildable_space())
    second = default_fpg_core_config_document(_buildable_space())
    first["candidate_scoring"]["evaluator_rules"][0]["settings"][
        "zone_config"
    ]["falloff_multiplier"] = 9.0
    assert second["candidate_scoring"]["evaluator_rules"][0]["settings"][
        "zone_config"
    ]["falloff_multiplier"] != 9.0

    authored = default_generation_document()["floor_plan_scoring"]["evaluators"]
    authored_rules = {rule["key"]: rule for rule in authored}
    effective = create_default_fpg_core_config(_buildable_space()).floor_plan_scoring
    effective_rules = {str(rule.key): rule for rule in effective.evaluators}
    assert set(authored_rules) == set(effective_rules)
    assert all(
        (rule["enabled"], rule["weight"])
        == (effective_rules[key].enabled, effective_rules[key].weight)
        for key, rule in authored_rules.items()
    )


def test_aggregate_snapshot_decoder_rejects_malformed_typed_settings():
    document = default_fpg_core_config_document(_buildable_space())
    document["candidate_search"]["trial_count"] = "37"
    with pytest.raises(TypeError, match="Expected int"):
        decode_fpg_core_config_snapshot(document)

    document = default_fpg_core_config_document(_buildable_space())
    document["candidate_scoring"]["evaluator_rules"][0]["settings"][
        "zone_config"
    ]["falloff_multiplier"] = float("nan")
    with pytest.raises(TypeError, match="finite"):
        decode_fpg_core_config_snapshot(document)

    document = default_fpg_core_config_document(_buildable_space())
    document["unexpected"] = True
    with pytest.raises(ValueError, match="Unknown"):
        decode_fpg_core_config_snapshot(document)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("enabled", "false"),
        ("order", True),
        ("order", 1.5),
        ("weight", True),
        ("weight", "1.0"),
        ("weight", float("inf")),
        ("minimum_score", True),
        ("minimum_score", "100"),
        ("minimum_score", float("nan")),
    ],
)
@pytest.mark.parametrize(
    ("section", "rules", "error"),
    [
        ("candidate_scoring", "evaluator_rules", CandidateScoringConfigurationError),
        ("floor_plan_scoring", "evaluators", FloorPlanScoringConfigurationError),
    ],
)
def test_scoring_snapshot_rejects_invalid_rule_controls(field, value, section, rules, error):
    document = default_fpg_core_config_document(_buildable_space())
    document[section][rules][0][field] = value
    with pytest.raises(error):
        decode_fpg_core_config_snapshot(document)


@pytest.mark.parametrize("index", [0, 1])
def test_candidate_typed_settings_do_not_bypass_portable_value_validation(index):
    document = default_fpg_core_config_document(_buildable_space())
    settings = document["candidate_scoring"]["evaluator_rules"][index]["settings"]
    settings["extra"] = {"nested": [float("nan")]}
    with pytest.raises(CandidateScoringConfigurationError, match="finite"):
        decode_fpg_core_config_snapshot(document)


@pytest.mark.parametrize(
    ("field", "value"), [("enabled", "false"), ("order", True), ("weight", "1")]
)
def test_floor_plan_scoring_snapshot_rejects_invalid_group_controls(field, value):
    document = default_fpg_core_config_document(_buildable_space())
    document["floor_plan_scoring"]["groups"][0][field] = value
    with pytest.raises(FloorPlanScoringConfigurationError):
        decode_fpg_core_config_snapshot(document)


@pytest.mark.parametrize(
    ("path", "error"),
    [
        (("preprocessing", "room_count_rules", 0, "client_selectable"), TypeError),
        (("floor_plan_solver", "initial", "solver", "cp_model_presolve"), TypeError),
        (("floor_plan_solver", "initial", "seed", "apply_hints"), TypeError),
        (("post_processing", "processors", 0, "required"), PostProcessingConfigurationError),
        (("post_processing", "processors", 2, "config", "enabled"), TypeError),
    ],
)
def test_configuration_snapshot_rejects_string_flags(path, error):
    document = default_fpg_core_config_document(_buildable_space())
    section = document
    for key in path[:-1]:
        section = section[key]
    section[path[-1]] = "false"
    with pytest.raises(error, match="boolean"):
        decode_fpg_core_config_snapshot(document)


def test_generic_configuration_decoder_rejects_coercion_and_non_finite_numbers():
    with pytest.raises(TypeError, match="Expected int"):
        decode_configuration_document(CandidateSearchConfig, {"trial_count": "37"})
    with pytest.raises((TypeError, ValueError)):
        decode_configuration_document(CandidateSearchConfig, {"random_seed": True})


def test_typed_configuration_serialization_round_trips_and_rejects_unknown_fields():
    original = CandidateSearchConfig(trial_count=37, random_seed=123)
    document = configuration_to_document(original)
    assert document == {"trial_count": 37, "max_grid_node_count": 250_000, "random_seed": 123}
    assert decode_configuration_document(CandidateSearchConfig, document) == original
    with pytest.raises(ValueError, match="Unknown"):
        decode_configuration_document(CandidateSearchConfig, {**document, "extra": 1})


def test_mapping_configuration_round_trip_preserves_enum_keys_and_any_settings_are_rejected():
    original = _buildable_space().active_profile
    document = configuration_to_document(original)
    assert decode_configuration_document(SetbackProfile, document) == original

    solver_profiles = create_default_fpg_core_config(_buildable_space()).floor_plan_solver
    with pytest.raises(TypeError, match="Any-typed settings"):
        decode_configuration_document(ProfileCatalog, configuration_to_document(solver_profiles))


def test_requirement_presets_are_fresh_and_custom_requirements_validate():
    assert available_requirement_presets() == ("full", "average")
    first = requirement_document("Full")
    second = requirement_document("full")
    first["rooms"].clear()
    assert second["rooms"]
    assert requirement_preset("average").rooms

    custom = deepcopy(second)
    custom["rooms"].append({"id": "bedroom_4", "name": "Bedroom 4", "room_type": "bedroom"})
    request = decode_requirement_document(custom)
    assert sum(room.room_type.value == "bedroom" for room in request.rooms) == 4

    custom["rooms"][0]["room_type"] = "unsupported"
    with pytest.raises(ValueError, match="unsupported"):
        decode_requirement_document(custom)


def test_invalid_custom_configuration_is_rejected():
    document = default_generation_document()
    document["candidate_search"] = {"trial_count": 0}
    with pytest.raises(ValueError, match="trial_count"):
        decode_fpg_core_config(document, buildable_space=_buildable_space())
