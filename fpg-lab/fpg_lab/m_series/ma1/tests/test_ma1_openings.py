"""Exercise the actual Core opening solver using MA1's stored policy."""
from copy import deepcopy
from math import hypot

import pytest

from fpg_core.domain import (
    ExecutionMode, FloorPlan, FloorPlanRoom, OpeningPurpose, OpeningType, Point, Polygon, RoomId, RoomType,
)
from fpg_core.floor_plan_openings import (
    OpeningGenerationRequest, OpeningGenerationStatus, generate_openings,
)
from fpg_lab.core.serialization import to_jsonable
from fpg_lab.m_series.ma1.canvas import result_payload
from fpg_lab.m_series.ma1.opening_view import reachable_rooms
from fpg_lab.m_series.ma1.openings import decode_opening_config, opening_category
from fpg_lab.m_series.ma1.storage import ROOT, read_json


def rectangle(x1, y1, x2, y2):
    return Polygon(tuple(Point(x, y) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))))


def test_local_opening_policy():
    payload = read_json(ROOT / "configuration.default.json")["ma1"]["opening_generation"]
    config = decode_opening_config(payload)
    assert config.interior_doors.resolve((RoomType.BATHROOM, RoomType.HALLWAY)).preferred_clearance == 1
    for policy in (config.interior_doors.default, *(value for _, value in config.interior_doors.overrides),
                   config.secondary_entrance_policy):
        assert policy is not None
        assert (policy.door_width, policy.minimum_clearance, policy.minimum_shared_wall) == (8, 1, 10)
    assert config.main_entrance_policy is not None and config.main_entrance_policy.door_width == 12
    assert config.main_entrance_policy.minimum_shared_wall == 14
    assert config.cased_opening_width_range == (9, 25)
    assert config.cased_opening_policy is not None
    assert config.cased_opening_policy.minimum_clearance == 0
    assert config.cased_opening_policy.minimum_shared_wall == 9
    assert config.policy.group_windows_by_wall
    assert config.policy.hallway_minimum_window_exposure == 50
    assert not config.policy.secondary_entrance_required
    assert decode_opening_config(to_jsonable(config)) == config


@pytest.mark.parametrize("hall_end", [79, 80])
def test_openings_after_geometry(hall_end):
    config = decode_opening_config(read_json(ROOT / "configuration.default.json")["ma1"]["opening_generation"])
    source = FloorPlan(rectangle(0, 0, 40, 100), [
        FloorPlanRoom(RoomId("veranda"), RoomType.VERANDA, "Veranda", rectangle(0, 0, 40, 10)),
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 10, 40, 30)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hallway", rectangle(0, 30, 12, hall_end)),
        FloorPlanRoom(RoomId("bath"), RoomType.BATHROOM, "Bathroom", rectangle(0, hall_end, 10, hall_end + 10)),
        FloorPlanRoom(RoomId("bed"), RoomType.BEDROOM, "Bedroom", rectangle(12, 30, 40, 65)),
        FloorPlanRoom(RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", rectangle(12, 65, 40, hall_end + 10)),
    ])
    original = deepcopy(source)
    execution = generate_openings(OpeningGenerationRequest(source, config), mode=ExecutionMode.DEBUG)
    assert execution.result.solved, execution.details
    generated = execution.result.floor_plan
    assert generated is not None
    assert source == original
    assert generated.rooms == source.rooms
    assert generated.boundary == source.boundary

    main = next(o for o in generated.openings if o.purpose is OpeningPurpose.MAIN_ENTRANCE)
    assert hypot(main.end.x - main.start.x, main.end.y - main.start.y) == 12
    assert set(main.connected_room_ids) == {"living", "veranda"}
    passage = next(o for o in generated.openings if o.purpose is OpeningPurpose.CASED_OPENING)
    assert set(passage.connected_room_ids) == {"living", "hall"}
    assert 9 <= hypot(passage.end.x - passage.start.x, passage.end.y - passage.start.y) <= 12
    bathroom = next(o for o in generated.openings if o.opening_type is OpeningType.DOOR and "bath" in o.connected_room_ids)
    assert bathroom.start == Point(1, hall_end) and bathroom.end == Point(9, hall_end)
    windows = [o for o in generated.openings if o.opening_type is OpeningType.WINDOW]
    living_windows = [o for o in windows if o.connected_room_ids == ("living",)]
    hall_windows = [o for o in windows if o.connected_room_ids == ("hall",)]
    assert not any("veranda" in o.connected_room_ids for o in windows)
    if hall_end == 79:
        assert not hall_windows
    if execution.result.status is OpeningGenerationStatus.OPTIMAL:
        assert len(living_windows) == 2
        assert all(o.start.y == o.end.y == 10 for o in living_windows)
        if hall_end == 80:
            assert len(hall_windows) == 2
    document = to_jsonable(generated)
    assert reachable_rooms(document) == {str(r.id) for r in generated.rooms}
    rooms = {r["id"]: r for r in document["rooms"]}
    assert opening_category(to_jsonable(passage), rooms) == "cased"
    data = result_payload(document, {"project_units_per_meter": 10}, "case", {}, "")
    assert any(o["category"] == "cased" for o in data["openings"])


@pytest.mark.parametrize("room_type,contact,expected", [
    (RoomType.BEDROOM, 9, False),
    (RoomType.BEDROOM, 10, True),
    (RoomType.HALLWAY, 8, False),
    (RoomType.HALLWAY, 9, True),
    (RoomType.VERANDA, 13, False),
    (RoomType.VERANDA, 14, True),
])
def test_minimum_opening_contacts(room_type, contact, expected):
    config = decode_opening_config(read_json(ROOT / "configuration.default.json")["ma1"]["opening_generation"])
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 10, 40, 40)),
        FloorPlanRoom(RoomId("other"), room_type, "Other", rectangle(0, 0, contact, 10)),
    ])
    result = generate_openings(OpeningGenerationRequest(source, config), mode=ExecutionMode.DEBUG).result
    assert result.solved is expected
    if expected:
        assert result.floor_plan is not None
        connection = next(o for o in result.floor_plan.openings
                          if set(o.connected_room_ids) == {"living", "other"} and o.opening_type is OpeningType.DOOR)
        expected_width = {RoomType.BEDROOM: 8, RoomType.HALLWAY: 9, RoomType.VERANDA: 12}[room_type]
        assert hypot(connection.end.x - connection.start.x, connection.end.y - connection.start.y) == expected_width
