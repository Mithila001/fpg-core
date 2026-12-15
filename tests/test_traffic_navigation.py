import pytest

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
from fpg_core.geometry_analysis import WalkingNavigation


@pytest.mark.parametrize("purpose", [OpeningPurpose.ROOM_CONNECTION, OpeningPurpose.CASED_OPENING, OpeningPurpose.MAIN_ENTRANCE])
def test_navigation_requires_a_door(purpose):
    def rectangle(x1, y1, x2, y2):
        return Polygon(
            tuple(Point(x, y) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)))
        )

    plan = FloorPlan(
        rectangle(0, 0, 40, 20),
        [
            FloorPlanRoom(RoomId("a"), RoomType.BEDROOM, "A", rectangle(0, 0, 20, 20)),
            FloorPlanRoom(RoomId("b"), RoomType.KITCHEN, "B", rectangle(20, 0, 40, 20)),
        ],
    )
    assert WalkingNavigation(plan).route("a", "b").distance is None
    plan.openings.append(
        FloorPlanOpening(
            OpeningId("door"),
            OpeningType.DOOR,
            purpose,
            Point(20, 5),
            Point(20, 15),
            (RoomId("a"), RoomId("b")),
        )
    )
    assert WalkingNavigation(plan).route("a", "b").distance is not None
    plan.openings[0].end = Point(20, 10)
    assert WalkingNavigation(plan).route("a", "b").distance is None
