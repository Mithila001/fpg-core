from copy import deepcopy

import pytest

from fpg_core import (
    BuildableSpaceConfig,
    available_requirement_presets,
    configuration_to_document,
    create_default_fpg_core_config,
    decode_configuration_document,
    decode_fpg_core_config,
    decode_requirement_document,
    default_generation_document,
    requirement_document,
    requirement_preset,
)
from fpg_core.candidate_search import CandidateSearchConfig
from fpg_core.domain import (
    LandSide,
    RoadType,
    SetbackCalculationMode,
    SetbackProfile,
    UsableLandConstraints,
    ValidationLimits,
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
