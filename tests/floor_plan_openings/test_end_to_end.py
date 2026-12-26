from __future__ import annotations

import copy

import pytest

from fpg_core.domain import (
    FloorPlan,
    FloorPlanOpening,
    OpeningId,
    OpeningPurpose,
    OpeningType,
    Point,
    RoomId,
)
from fpg_core.floor_plan_openings import DEFAULT_OPENING_PROFILE, GeometryConfig
from fpg_core.floor_plan_openings.api import (
    OpeningDiagnostics,
    OpeningGenerationRequest,
    generate_openings,
)
from fpg_core.floor_plan_openings.exceptions import OpeningInputError


def test_production_and_debug_execution(floor_plan: FloorPlan) -> None:
    source = copy.deepcopy(floor_plan)

    production = generate_openings(
        OpeningGenerationRequest(floor_plan), config=DEFAULT_OPENING_PROFILE
    )
    explicit_production = generate_openings(
        OpeningGenerationRequest(floor_plan),
        config=DEFAULT_OPENING_PROFILE,
        include_details=False,
    )
    debug = generate_openings(
        OpeningGenerationRequest(floor_plan),
        config=DEFAULT_OPENING_PROFILE,
        include_details=True,
    )

    assert production.result.solved
    assert production.details is None
    assert explicit_production.result.status is production.result.status
    assert explicit_production.details is None
    assert floor_plan == source
    assert debug.result.status is production.result.status
    assert isinstance(debug.details, OpeningDiagnostics)
    assert debug.details.analyzed_wall_count > 0
    assert floor_plan == source


def test_invalid_input_is_rejected(floor_plan: FloorPlan) -> None:
    invalid = copy.deepcopy(floor_plan)
    invalid.openings.append(
        FloorPlanOpening(
            id=OpeningId("existing"),
            opening_type=OpeningType.DOOR,
            purpose=OpeningPurpose.ROOM_CONNECTION,
            start=Point(20, 5),
            end=Point(20, 10),
            connected_room_ids=(RoomId("living"), RoomId("bedroom")),
        )
    )

    with pytest.raises(OpeningInputError, match="without existing openings"):
        generate_openings(
            OpeningGenerationRequest(invalid), config=DEFAULT_OPENING_PROFILE
        )


def test_invalid_mode_is_rejected(floor_plan: FloorPlan) -> None:
    with pytest.raises(OpeningInputError, match="include_details"):
        generate_openings(
            OpeningGenerationRequest(floor_plan),
            config=DEFAULT_OPENING_PROFILE,
            include_details="debug",  # type: ignore[arg-type]
        )


def test_default_corner_clearance_is_five_project_units():
    assert GeometryConfig().corner_clearance == 5.0
