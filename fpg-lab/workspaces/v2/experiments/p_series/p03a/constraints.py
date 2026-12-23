"""Experimental P-03-A hard policies; never installed in the default registry."""
from fpg_core.domain import RoomType
from fpg_core.floor_plan_solver import FloorPlanSolver
from fpg_core.floor_plan_solver.constraints.geometry import adjacency_literal, exact_or_literal
from fpg_core.floor_plan_solver.constraints.h_room_relations import HardRoomRelationsConstraint
from fpg_core.floor_plan_solver.constraints.h_aspect_ratio import AspectRatioConstraint
from fpg_core.floor_plan_solver.constraints.exposure import exposure_literal

from .sizing import SPECIAL_DIMENSIONS


# Intentionally hardcoded experimental relationship policy until proven by R&D.
RELATION_CONTACT = 10
KITCHEN_DINING_TRAVEL_LIMIT = 40


def _rooms(context, room_type):
    return [r for r in context.room_variables.values() if r.room.room_type == room_type]


def _all(context, *literals):
    """A witness for an allowed conjunction (one-way reification is sufficient)."""
    result = context.model.NewBoolVar(context.new_name("ma1_path"))
    context.model.AddBoolAnd(literals).OnlyEnforceIf(result)
    return result


class HallwayConnectivity:
    key = "hallway_connectivity"
    supports_assumptions = True

    def apply(self, context, settings):
        hallway_types = set(settings.get("hallway_room_types", (RoomType.HALLWAY,)))
        anchor_types = set(settings.get("anchor_room_types", (RoomType.LIVING_ROOM,)))
        overlap = max(1, context.problem.scale.minimum_length(settings.get("minimum_overlap", 10)))
        rooms = list(context.room_variables.values())
        halls = [r for r in rooms if r.room.room_type in hallway_types]
        anchors = [r for r in rooms if r.room.room_type in anchor_types]
        destinations = [r for r in rooms if r.room.room_type not in hallway_types | anchor_types]

        def adjacent(a, b):
            return adjacency_literal(context, a, b, overlap)

        direct = {
            h.room.id_key: exact_or_literal(context, [adjacent(h, a) for a in anchors], "ma1_anchor")
            for h in halls
        }
        for hall in halls:
            # A single intermediary must itself connect directly to living.
            options = [direct[hall.room.id_key]]
            options.extend(
                _all(context, adjacent(hall, other), direct[other.room.id_key])
                for other in halls if other is not hall
            )
            context.require(context.model.AddBoolOr(options)).OnlyEnforceIf(hall.present)
            # Preserve the existing destination-room requirement.
            context.require(context.model.AddBoolOr([adjacent(hall, r) for r in destinations])).OnlyEnforceIf(hall.present)


def _near_via_hall(context, kitchen, dining, hall, overlap):
    """Existence of a <=40-unit straight walking segment in the rectangular hall.

    Each endpoint lies on a qualifying shared wall. Non-overlap guarantees the
    endpoints are on boundaries; the connecting segment stays inside the hall.
    """
    model = context.model
    floor = context.problem.floor
    via = _all(context, adjacency_literal(context, kitchen, hall, overlap),
               adjacency_literal(context, dining, hall, overlap))
    points = []
    for room in (kitchen, dining):
        x = model.NewIntVar(0, floor.width, context.new_name("ma1_connection_x"))
        y = model.NewIntVar(0, floor.length, context.new_name("ma1_connection_y"))
        for item in (room, hall):
            model.Add(x >= item.x).OnlyEnforceIf(via)
            model.Add(x <= item.x_end).OnlyEnforceIf(via)
            model.Add(y >= item.y).OnlyEnforceIf(via)
            model.Add(y <= item.y_end).OnlyEnforceIf(via)
        points.append((x, y))
    squares = []
    for axis, limit in enumerate((floor.width, floor.length)):
        delta = model.NewIntVar(-limit, limit, context.new_name("ma1_travel_delta"))
        square = model.NewIntVar(0, limit * limit, context.new_name("ma1_travel_square"))
        model.Add(delta == points[0][axis] - points[1][axis])
        model.AddMultiplicationEquality(square, [delta, delta])
        squares.append(square)
    distance = context.problem.scale.maximum_length(KITCHEN_DINING_TRAVEL_LIMIT)
    model.Add(sum(squares) <= distance * distance).OnlyEnforceIf(via)
    return via


class RoomRelationships(HardRoomRelationsConstraint):
    """Keep ordinary relationships and apply the fixed kitchen/dining policies."""

    supports_assumptions = True

    def apply(self, context, settings):
        super().apply(context, settings)
        overlap = max(1, context.problem.scale.minimum_length(RELATION_CONTACT))
        living = _rooms(context, RoomType.LIVING_ROOM)
        kitchens = _rooms(context, RoomType.KITCHEN)
        dining_rooms = _rooms(context, RoomType.DINING_ROOM)
        halls = _rooms(context, RoomType.HALLWAY)

        # A main entrance must fit between the veranda and living room.
        # The effective setting is added for new profiles, not historical runs.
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
                _near_via_hall(context, kitchen, dining, hall, overlap)
                for kitchen in kitchens for hall in halls
            ]
            context.require(context.model.AddBoolOr(options)).OnlyEnforceIf(dining.present)


class RoomShapeConstraint(AspectRatioConstraint):
    """Reuse the directional Core rule except for the new P-03-A veranda policy."""

    def apply(self, context, settings):
        special = settings.get(SPECIAL_DIMENSIONS)
        if special is None:
            # Preserve legacy snapshot behavior.
            return super().apply(context, settings)
        ordinary = dict(settings)
        ordinary["excluded_room_types"] = tuple(dict.fromkeys((
            *ordinary.get("excluded_room_types", ()), RoomType.VERANDA,
        )))
        super().apply(context, ordinary)

        minimum_length = context.problem.scale.minimum_length(special["garage_minimum_length"])
        for room in _rooms(context, RoomType.GARAGE):
            context.require(context.model.Add(room.length >= minimum_length)).OnlyEnforceIf(room.present)

        precision = int(settings.get("precision", 1000))
        ratio = special["veranda_ratio"]
        low = round(ratio["min_ratio"] * precision)
        high = round(ratio["max_ratio"] * precision)
        for room in _rooms(context, RoomType.VERANDA):
            # One of two orientations must satisfy the same long/short ratio.
            # Guard every policy inequality for infeasibility analysis.
            horizontal = context.model.NewBoolVar(context.new_name("ma1_veranda_horizontal"))
            if special.get("side_exposure"):
                context.require(context.model.AddBoolOr([
                    exposure_literal(context, room, "left"),
                    exposure_literal(context, room, "right"),
                ])).OnlyEnforceIf([room.present, horizontal.Not()])
            for long_side, short_side, orientation in (
                (room.width, room.length, horizontal),
                (room.length, room.width, horizontal.Not()),
            ):
                context.require(context.model.Add(long_side * precision >= short_side * low)).OnlyEnforceIf(
                    [room.present, orientation])
                context.require(context.model.Add(long_side * precision <= short_side * high)).OnlyEnforceIf(
                    [room.present, orientation])


def build_registry():
    registry = FloorPlanSolver().registry
    registry.hard["hallway_connectivity"] = HallwayConnectivity()
    registry.hard["room_relations"] = RoomRelationships()
    registry.hard["aspect_ratio"] = RoomShapeConstraint()
    return registry
