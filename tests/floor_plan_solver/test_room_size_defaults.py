from typing import Any


def test_proportionality_penalties_and_validation():
    from types import SimpleNamespace

    import pytest
    from ortools.sat.python import cp_model

    from fpg_core.domain import RoomType
    from fpg_core.floor_plan_solver.constraints.s_room_size_relations import (
        RoomSizeRelationsConstraint,
    )
    from fpg_core.floor_plan_solver.exceptions import InvalidProfileError

    def evaluate(areas, settings):
        model: Any = cp_model.CpModel()
        rooms = {
            index: SimpleNamespace(
                room=SimpleNamespace(room_type=room_type, max_area=100),
                area=model.NewConstant(area),
            )
            for index, (room_type, area) in enumerate(areas)
        }
        counter = iter(range(1000))
        context: Any = SimpleNamespace(
            model=model,
            room_variables=rooms,
            new_name=lambda name: f"{name}_{next(counter)}",
        )
        penalty = RoomSizeRelationsConstraint().build_penalty(context, settings)
        solver = cp_model.CpSolver()
        assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        return solver.Value(penalty) if not isinstance(penalty, int) else penalty

    settings = {
        "cross_type_rules": [
            {
                "compared_type": RoomType.KITCHEN,
                "reference_type": RoomType.LIVING_ROOM,
                "min_ratio": 0.4,
                "max_ratio": 0.8,
            }
        ],
        "same_type_rules": [
            {"room_type": RoomType.BEDROOM, "maximum_spread_ratio": 0.25}
        ],
    }
    rooms = [
        (RoomType.KITCHEN, 50),
        (RoomType.LIVING_ROOM, 100),
        (RoomType.BEDROOM, 40),
        (RoomType.BEDROOM, 50),
    ]
    assert evaluate(rooms, settings) == 0
    assert evaluate(rooms[:-1] + [(RoomType.BEDROOM, 70)], settings) > 0
    assert evaluate([(RoomType.KITCHEN, 50)], settings) == 0
    with pytest.raises(InvalidProfileError):
        evaluate(rooms, {"rules": []})
    with pytest.raises(InvalidProfileError):
        evaluate(rooms, {"cross_type_rules": settings["cross_type_rules"] * 2})
