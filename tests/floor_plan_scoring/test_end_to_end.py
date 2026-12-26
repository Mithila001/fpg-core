from __future__ import annotations

import copy
from dataclasses import replace

import pytest

from fpg_core.domain import (
    FloorPlan,
    FloorPlanGenerationSpec,
    FloorSpec,
    RoomId,
    RoomSizeSpec,
    RoomSpec,
    RoomType,
)
from fpg_core.floor_plan_scoring.api import (
    FloorPlanScoringDetails,
    FloorPlanScoringRequest,
    create_default_profile,
    score_floor_plan,
)
from fpg_core.floor_plan_scoring.exceptions import ScoringInputError


@pytest.fixture
def generation_spec(generation_spec: FloorPlanGenerationSpec) -> FloorPlanGenerationSpec:
    return replace(
        generation_spec,
        floor=FloorSpec(width=60, length=20),
        rooms=(*generation_spec.rooms, RoomSpec(
            RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", RoomSizeSpec(5, 20, 40, 400)
        )),
    )


def test_production_and_debug_execution(
    floor_plan: FloorPlan,
    generation_spec: FloorPlanGenerationSpec,
) -> None:
    scoring_input = FloorPlanScoringRequest(
        floor_plan,
        generation_spec,
    )
    config = create_default_profile()

    production = score_floor_plan(scoring_input, config=config)
    explicit_production = score_floor_plan(
        scoring_input,
        config=config,
        include_details=False,
    )
    debug = score_floor_plan(scoring_input, config=config, include_details=True)

    assert production.details is None
    assert production.metadata.include_details is False
    assert explicit_production.result == production.result
    assert explicit_production.details is None
    assert debug.result == production.result
    assert isinstance(debug.details, FloorPlanScoringDetails)
    assert debug.result.group_results
    assert debug.details.evaluator_results
    assert any(item.metrics for item in debug.details.evaluator_results)
    assert debug.result.passed_critical
    assert all(item.status.value in {"completed", "not_applicable", "skipped"}
               for item in debug.details.evaluator_results)


def test_critical_failure_short_circuits_later_groups(
    floor_plan: FloorPlan,
    generation_spec: FloorPlanGenerationSpec,
) -> None:
    invalid_plan = copy.deepcopy(floor_plan)
    invalid_plan.rooms[1].boundary = invalid_plan.rooms[0].boundary

    scoring_input = FloorPlanScoringRequest(
        invalid_plan,
        generation_spec,
    )
    config = create_default_profile()
    production = score_floor_plan(scoring_input, config=config)
    execution = score_floor_plan(
        scoring_input,
        config=config,
        include_details=True,
    )

    assert execution.result == production.result
    assert not execution.result.passed_critical
    assert execution.result.critical_failure is not None
    assert execution.details is not None
    assert any(
        item.status.value == "skipped" for item in execution.result.group_results
    )


def test_invalid_mode_is_rejected(
    floor_plan: FloorPlan,
    generation_spec: FloorPlanGenerationSpec,
) -> None:
    with pytest.raises(ScoringInputError, match="include_details"):
        score_floor_plan(
            FloorPlanScoringRequest(
                floor_plan,
                generation_spec,
            ),
            config=create_default_profile(),
            include_details="debug",  # type: ignore[arg-type]
        )
