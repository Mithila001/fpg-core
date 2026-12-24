"""Adapt the authoritative saved P-03-A completion for Core quantities."""

from fpg_core.domain import (
    FloorPlan,
    FloorPlanOpening,
    FloorPlanRoom,
    OpeningId,
    OpeningPurpose,
    OpeningType,
    Point,
    Polygon,
    RoomId,
    RoomType,
)
from fpg_core.floor_plan_quantities import (
    DEFAULT_QUANTITIES_CONFIG,
    FloorPlanQuantitiesConfig,
    FloorPlanQuantityRequest,
    FloorPlanQuantityResult,
    calculate_quantities,
)

from experiments.p_series.p03a.export import export_stage
from experiments.p_series.p03a.openings import OPENING_STAGE


_SUCCESS = {"feasible", "optimal", "success"}


def completed_floor_plan(record: dict, case: dict) -> FloorPlan:
    """Deserialize the saved opening-generation result used by the viewer export."""
    stage = None
    for candidate in reversed(case.get("stages") or []):
        if candidate.get("name") != OPENING_STAGE:
            continue
        result = ((candidate.get("data") or {}).get("result") or {})
        status = result.get("status")
        if isinstance(result.get("floor_plan"), dict) and (not status or status in _SUCCESS):
            stage = candidate
            break
    if stage is None:
        raise ValueError("No completed floor plan with generated openings is available.")

    serialized = export_stage(record, case, stage)["floor_plan"]
    if not isinstance(serialized.get("openings"), list):
        raise ValueError("The completed floor plan has no generated opening data.")

    rooms = [
        FloorPlanRoom(
            id=RoomId(str(room["id"])),
            room_type=RoomType(room["room_type"]),
            name=str(room.get("name") or room["id"]),
            boundary=Polygon(
                tuple(Point(float(point["x"]), float(point["y"])) for point in room["boundary"]["points"])
            ),
        )
        for room in serialized["rooms"]
    ]
    openings = [
        FloorPlanOpening(
            id=OpeningId(str(opening["id"])),
            opening_type=OpeningType(opening["opening_type"]),
            purpose=OpeningPurpose(opening["purpose"]),
            start=Point(float(opening["start"]["x"]), float(opening["start"]["y"])),
            end=Point(float(opening["end"]["x"]), float(opening["end"]["y"])),
            connected_room_ids=tuple(RoomId(str(room_id)) for room_id in opening["connected_room_ids"]),
        )
        for opening in serialized["openings"]
    ]
    boundary = serialized["boundary"]
    return FloorPlan(
        boundary=Polygon(
            tuple(Point(float(point["x"]), float(point["y"])) for point in boundary["points"])
        ),
        rooms=rooms,
        openings=openings,
    )


def calculate_case_quantities(
    record: dict,
    case: dict,
    config: FloorPlanQuantitiesConfig = DEFAULT_QUANTITIES_CONFIG,
) -> FloorPlanQuantityResult:
    plan = completed_floor_plan(record, case)
    return calculate_quantities(FloorPlanQuantityRequest(plan, config))
