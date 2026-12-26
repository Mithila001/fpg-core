import pytest

from fpg_core import (
    BuildableSpaceConfig,
    CoreError,
    ExecutionError,
    FpgCoreConfigError,
    InvalidConfigurationError,
    InvalidInputError,
    create_default_fpg_core_config,
)
from fpg_core.domain import (
    ExecutionMetadata,
    FeatureExecution,
    LandSide,
    RoadType,
    SetbackCalculationMode,
    SetbackProfile,
    UsableLandConstraints,
    ValidationLimits,
)
from fpg_core.floor_plan_solver.exceptions import InvalidSpecificationError
from fpg_core.floor_plan_post_processing.exceptions import RollbackError


def test_execution_contract_records_detail_preference_and_allows_none_details():
    execution = FeatureExecution(
        result="ok",
        details=None,
        metadata=ExecutionMetadata(include_details=False, duration_seconds=0),
    )

    assert execution.details is None
    assert execution.metadata.include_details is False

    with pytest.raises(TypeError, match="include_details must be a boolean"):
        ExecutionMetadata(include_details=1, duration_seconds=0)


def test_shared_errors_preserve_feature_specific_catch_types():
    assert issubclass(InvalidSpecificationError, CoreError)
    assert issubclass(InvalidSpecificationError, InvalidInputError)
    assert issubclass(RollbackError, CoreError)
    assert issubclass(RollbackError, ExecutionError)
    assert issubclass(FpgCoreConfigError, InvalidConfigurationError)


def test_default_aggregate_builds_and_validates_new_feature_config_sections():
    setback = SetbackProfile(
        name="test",
        status="active",
        description="test profile",
        calculation_mode=SetbackCalculationMode.BASE_PLUS_ROAD_ADJUSTMENT,
        base_setbacks={side: 10 for side in LandSide},
        road_adjustments={road: {side: 0 for side in LandSide} for road in RoadType},
    )
    buildable = BuildableSpaceConfig(
        active_profile=setback,
        usable_land_constraints=UsableLandConstraints(100, 100, 10, 100),
        validation_limits=ValidationLimits(4, 50, 10_000),
    )

    config = create_default_fpg_core_config(buildable)

    assert config.floor_plan_quantities.wall_height == 2.8
    assert config.ventilation.project_units_per_meter == config.project_units_per_meter
    assert config.wall_analysis.coordinate_scale == 10
