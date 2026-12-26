from __future__ import annotations

from fractions import Fraction
from itertools import combinations
from typing import Any

from ..model import ModelContext, RoomVariables
from ..shared_wall_config import FULLY_SHARED_WALL_KEY
from .base import PENALTY_MAX, ConstraintSettings, ceil_ratio


class FullySharedWallConstraint:
    """Require positive contact and near-complete coverage on selected walls."""

    key = FULLY_SHARED_WALL_KEY
    supports_assumptions = True

    def apply(self, context: ModelContext, settings: ConstraintSettings) -> None:
        for room, shared, rule in _shared_wall_groups(context, settings):
            _require_wall_group(context, room, shared, rule)


class SoftFullySharedWallConstraint:
    """Minimize the missing shared-wall coverage of the best allowed wall group."""

    key = FULLY_SHARED_WALL_KEY

    def build_penalty(self, context: ModelContext, settings: ConstraintSettings):
        penalties = []
        active = []
        model = context.model
        floor = context.problem.floor
        limit = 2 * (floor.width + floor.length)
        for room, shared, rule in _shared_wall_groups(context, settings):
            count = rule["minimum_shared_sides"]
            lengths = (room.width, room.length, room.width, room.length)
            allowance = min(
                Fraction(str(rule.get("uncovered_length_tolerance", 0)))
                * context.problem.scale.factor // 1,
                limit,
            )
            options = []
            absent_sides = {}
            for group in combinations(range(4), count):
                if count == 2 and rule["arrangement"] == "adjacent" and group[1] - group[0] == 2:
                    continue
                total = model.NewIntVar(1, limit, context.new_name("shared_wall_total"))
                model.AddMaxEquality(total, [1, sum(lengths[i] for i in group)])
                missing = []
                for i in group:
                    # A side without contact still incurs a penalty even if tolerance
                    # would otherwise cover the entire side.
                    if i not in absent_sides:
                        absent = model.NewBoolVar(context.new_name("shared_wall_absent"))
                        model.Add(shared[i] == 0).OnlyEnforceIf(absent)
                        model.Add(shared[i] >= 1).OnlyEnforceIf([room.present, absent.Not()])
                        model.AddImplication(absent, room.present)
                        absent_sides[i] = absent
                    missing.append(absent_sides[i])
                excess = model.NewIntVar(0, limit, context.new_name("shared_wall_excess"))
                model.AddMaxEquality(excess, [
                    sum(lengths[i] - shared[i] for i in group) - allowance,
                    sum(missing),
                    0,
                ])
                options.append(ceil_ratio(
                    context, PENALTY_MAX * excess, total, PENALTY_MAX,
                    denominator_max=limit,
                ))
            if len(options) == 1:
                best = options[0]
            else:
                best = model.NewIntVar(0, PENALTY_MAX, context.new_name("shared_wall_best"))
                model.AddMinEquality(best, options)
            penalties.append(best)
            active.append(room.present)
        if not penalties:
            return 0
        count = model.NewIntVar(1, len(active), context.new_name("shared_wall_active_count"))
        model.AddMaxEquality(count, [1, sum(active)])
        return ceil_ratio(context, sum(penalties), count, PENALTY_MAX, denominator_max=len(active))


def _shared_wall_groups(context: ModelContext, settings: ConstraintSettings):
    rooms = tuple(context.room_variables.values())
    room_types = {room.room.room_type for room in rooms}
    rules_by_room = {}
    for room in rooms:
        rules = [
            rule
            for rule in settings["rules"]
            if rule["minimum_shared_sides"] > 0
            and room.room.room_type in rule["room_types"]
            and (
                "when" not in rule
                or (rule["when"]["room_type"] in room_types)
                == rule["when"]["exists"]
            )
        ]
        if rules:
            rules_by_room[room.room.id_key] = rules
    if not rules_by_room:
        return

    # Sides run clockwise: front, right, back, left.
    overlaps: dict[str, tuple[list[Any], ...]] = {
        key: ([], [], [], []) for key in rules_by_room
    }
    floor = context.problem.floor
    limits = (floor.width, floor.length, floor.width, floor.length)
    for first, second in combinations(rooms, 2):
        first_sides = overlaps.get(first.room.id_key)
        second_sides = overlaps.get(second.room.id_key)
        if first_sides is None and second_sides is None:
            continue
        faces_a = (first.y, first.x_end, first.y_end, first.x)
        faces_b = (second.y, second.x_end, second.y_end, second.x)
        projections = (
            _projected_overlap(
                context, first.x, first.x_end, second.x, second.x_end, floor.width
            ),
            _projected_overlap(
                context, first.y, first.y_end, second.y, second.y_end, floor.length
            ),
        )
        for side, face in enumerate(faces_a):
            opposite = (side + 2) % 4
            shared = _touching_overlap(
                context,
                face,
                faces_b[opposite],
                projections[side % 2],
                limits[side],
            )
            if first_sides is not None:
                first_sides[side].append(shared)
            if second_sides is not None:
                second_sides[opposite].append(shared)

    for key, rules in rules_by_room.items():
        room = context.room_variables[key]
        shared_sides = tuple(sum(segments) for segments in overlaps[key])
        for rule in rules:
            yield room, shared_sides, rule



def _projected_overlap(
    context: ModelContext,
    start_a: Any,
    end_a: Any,
    start_b: Any,
    end_b: Any,
    limit: int,
) -> Any:
    model = context.model
    start = model.NewIntVar(0, limit, context.new_name("shared_wall_start"))
    end = model.NewIntVar(0, limit, context.new_name("shared_wall_end"))
    span = model.NewIntVar(-limit, limit, context.new_name("shared_wall_span"))
    overlap = model.NewIntVar(0, limit, context.new_name("shared_wall_projection"))
    model.AddMaxEquality(start, [start_a, start_b])
    model.AddMinEquality(end, [end_a, end_b])
    model.Add(span == end - start)
    model.AddMaxEquality(overlap, [0, span])
    return overlap


def _touching_overlap(
    context: ModelContext, face_a: Any, face_b: Any, projection: Any, limit: int
) -> Any:
    model = context.model
    touches = model.NewBoolVar(context.new_name("shared_wall_touches"))
    shared = model.NewIntVar(0, limit, context.new_name("shared_wall_contact"))
    model.Add(face_a == face_b).OnlyEnforceIf(touches)
    model.Add(face_a != face_b).OnlyEnforceIf(touches.Not())
    model.Add(shared == projection).OnlyEnforceIf(touches)
    model.Add(shared == 0).OnlyEnforceIf(touches.Not())
    return shared


def _require_wall_group(
    context: ModelContext,
    room: RoomVariables,
    shared: tuple[Any, ...],
    rule: ConstraintSettings,
) -> None:
    count = rule["minimum_shared_sides"]
    groups = tuple(combinations(range(4), count))
    if count == 2 and rule["arrangement"] == "adjacent":
        groups = tuple(group for group in groups if group[1] - group[0] != 2)

    floor = context.problem.floor
    tolerance = rule.get("uncovered_length_tolerance", 0)
    # Use the coordinate scale with an exact floor, including near grid boundaries.
    length = (
        Fraction(str(tolerance)) if type(tolerance) is float else Fraction(tolerance)
    )
    allowance = min(
        length * context.problem.scale.factor // 1, 2 * (floor.width + floor.length)
    )
    lengths = (room.width, room.length, room.width, room.length)
    # Non-overlap makes the positive segments on a wall disjoint.
    uncovered = tuple(
        length - contact for length, contact in zip(lengths, shared, strict=True)
    )
    model = context.model
    choices = []
    for group in groups:
        enforced_by = [room.present]
        if len(groups) > 1:
            choice = model.NewBoolVar(
                context.new_name("shared_wall_group", room.room.id_key)
            )
            choices.append(choice)
            enforced_by.append(choice)
        for side in group:
            context.require(model.Add(shared[side] > 0)).OnlyEnforceIf(enforced_by)
        context.require(
            model.Add(sum(uncovered[side] for side in group) <= allowance)
        ).OnlyEnforceIf(enforced_by)
    if choices:
        context.require(model.AddBoolOr(choices)).OnlyEnforceIf(room.present)
