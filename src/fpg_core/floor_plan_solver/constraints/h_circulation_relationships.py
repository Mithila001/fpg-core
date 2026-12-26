from ...domain import RoomType
from .geometry import adjacency_literal


def _rooms(context, room_type):
    return [r for r in context.room_variables.values() if r.room.room_type == room_type]


def _all(context, *literals):
    """A witness for an allowed conjunction (one-way reification is sufficient)."""
    result = context.model.NewBoolVar(context.new_name("path"))
    context.model.AddBoolAnd(literals).OnlyEnforceIf(result)
    return result


def _near_via_hall(context, kitchen, dining, hall, overlap, travel_limit):
    """Build a witness for a bounded straight walking segment in the hallway.

    Each endpoint lies on a qualifying shared wall. Non-overlap guarantees the
    endpoints are on boundaries; the connecting segment stays inside the hall.
    """
    model = context.model
    floor = context.problem.floor
    via = _all(context, adjacency_literal(context, kitchen, hall, overlap),
               adjacency_literal(context, dining, hall, overlap))
    points = []
    for room in (kitchen, dining):
        x = model.NewIntVar(0, floor.width, context.new_name("connection_x"))
        y = model.NewIntVar(0, floor.length, context.new_name("connection_y"))
        for item in (room, hall):
            model.Add(x >= item.x).OnlyEnforceIf(via)
            model.Add(x <= item.x_end).OnlyEnforceIf(via)
            model.Add(y >= item.y).OnlyEnforceIf(via)
            model.Add(y <= item.y_end).OnlyEnforceIf(via)
        points.append((x, y))
    squares = []
    for axis, limit in enumerate((floor.width, floor.length)):
        delta = model.NewIntVar(-limit, limit, context.new_name("travel_delta"))
        square = model.NewIntVar(0, limit * limit, context.new_name("travel_square"))
        model.Add(delta == points[0][axis] - points[1][axis])
        model.AddMultiplicationEquality(square, [delta, delta])
        squares.append(square)
    distance = context.problem.scale.maximum_length(travel_limit)
    model.Add(sum(squares) <= distance * distance).OnlyEnforceIf(via)
    return via


class CirculationRelationshipsConstraint:
    """Require kitchen and dining access, with optional veranda contact."""

    key = "circulation_relationships"
    supports_assumptions = True

    def apply(self, context, settings):
        overlap = max(1, context.problem.scale.minimum_length(settings.get("minimum_overlap", 10)))
        travel_limit = settings.get("maximum_travel", 40)
        living = _rooms(context, RoomType.LIVING_ROOM)
        kitchens = _rooms(context, RoomType.KITCHEN)
        dining_rooms = _rooms(context, RoomType.DINING_ROOM)
        halls = _rooms(context, RoomType.HALLWAY)

        # A main entrance must fit between the veranda and living room.
        veranda_contact = settings.get("veranda_living_minimum_overlap")
        if veranda_contact is not None and living:
            minimum = max(1, context.problem.scale.minimum_length(veranda_contact))
            for veranda in _rooms(context, RoomType.VERANDA):
                options = [adjacency_literal(context, veranda, room, minimum) for room in living]
                context.require(context.model.AddBoolOr(options)).OnlyEnforceIf(veranda.present)

        def adjacent(a, b):
            return adjacency_literal(context, a, b, overlap)

        for room in kitchens + dining_rooms:
            options = [adjacent(room, anchor) for anchor in living]
            options += [
                _all(context, adjacent(room, hall), adjacent(hall, anchor))
                for hall in halls for anchor in living
            ]
            context.require(context.model.AddBoolOr(options)).OnlyEnforceIf(room.present)
        for dining in dining_rooms:
            options = [adjacent(dining, kitchen) for kitchen in kitchens]
            options += [
                _near_via_hall(context, kitchen, dining, hall, overlap, travel_limit)
                for kitchen in kitchens for hall in halls
            ]
            context.require(context.model.AddBoolOr(options)).OnlyEnforceIf(dining.present)
