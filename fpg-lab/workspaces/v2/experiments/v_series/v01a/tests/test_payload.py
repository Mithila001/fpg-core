from experiments.v_series.v01a.ui import _case_payload


def test_mapped_case_uses_active_specification_for_final_payload():
    plan = {
        "boundary": {"points": [
            {"x": 0, "y": 0}, {"x": 100, "y": 0},
            {"x": 100, "y": 80}, {"x": 0, "y": 80},
        ]},
        "rooms": [{
            "id": "living",
            "name": "Living",
            "room_type": "living_room",
            "boundary": {"points": [
                {"x": 0, "y": 0}, {"x": 50, "y": 0},
                {"x": 50, "y": 40}, {"x": 0, "y": 40},
            ]},
        }],
        "openings": [{
            "id": "window-1",
            "opening_type": "window",
            "start": {"x": 10, "y": 0},
            "end": {"x": 20, "y": 0},
            "connected_room_ids": ["living"],
        }],
    }
    record = {
        "snapshot": {
            "maps": {
                "case-b": {
                    "specification": {"floor": {"width": 90, "length": 70}},
                    "project_units_per_meter": 10,
                },
            },
        },
    }
    case = {
        "name": "case-b",
        "floor_plan": plan,
        "active_specification": {"floor": {"width": 100, "length": 80}},
    }

    payload = _case_payload(record, case)

    assert payload["floor"] == {"width": 100, "length": 80}
    assert [room["id"] for room in payload["rooms"]] == ["living"]
    assert [opening["id"] for opening in payload["openings"]] == ["window-1"]
    assert payload["units"] == 10


def test_case_without_final_plan_has_no_payload():
    assert _case_payload({"snapshot": {}}, {"name": "empty", "floor_plan": None}) is None
