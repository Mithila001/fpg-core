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
from fpg_core.geometry_analysis import WallAnalysisConfig

from experiments.p_series.p03a.export import export_stage
from experiments.p_series.p03a.openings import OPENING_STAGE


_SUCCESS = {"feasible", "optimal", "success"}


def completed_opening_stage(case: dict) -> dict:
    """Return the latest usable successful opening-generation stage."""
    for candidate in reversed(case.get("stages") or []):
        if not isinstance(candidate, dict) or candidate.get("name") != OPENING_STAGE:
            continue
        data = candidate.get("data")
        result = data.get("result") if isinstance(data, dict) else None
        result = result if isinstance(result, dict) else {}
        status = result.get("status")
        plan = result.get("floor_plan")
        if (
            isinstance(plan, dict) and plan
            and isinstance(plan.get("boundary"), dict)
            and isinstance(plan.get("rooms"), list)
            and isinstance(plan.get("openings"), list)
            and (not status or (isinstance(status, str) and status in _SUCCESS))
        ):
            return candidate
    raise ValueError("No completed floor plan with generated openings is available.")


def completed_floor_plan(record: dict, case: dict) -> FloorPlan:
    """Deserialize the saved opening-generation result used by the viewer export."""
    stage = completed_opening_stage(case)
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
    stage = completed_opening_stage(case)
    units = int(export_stage(record, case, stage)["project_units_per_meter"])
    return calculate_quantities(
        FloorPlanQuantityRequest(plan),
        config=config,
        wall_analysis_config=WallAnalysisConfig(project_units_per_meter=units),
    ).result
