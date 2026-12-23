from __future__ import annotations

from ..exceptions import InvalidProfileError
from ..model import ModelContext
from .base import PENALTY_MAX, ConstraintSettings, ceil_ratio, require_room_types


class RoomOrientationConstraint:
    """Prefer a room's longer side along a chosen floor axis, without forcing it."""

    key = "room_orientation"

    def build_penalty(self, context: ModelContext, settings: ConstraintSettings):
        if set(settings) != {"room_types", "preferred_axis"}:
            raise InvalidProfileError(
                "room_orientation requires room_types and preferred_axis"
            )
        room_types = require_room_types(
            settings["room_types"], "room_orientation.room_types"
        )
        if not room_types:
            raise InvalidProfileError("room_orientation.room_types cannot be empty")
        axis = settings["preferred_axis"]
        if axis not in ("x", "y"):
            raise InvalidProfileError("room_orientation.preferred_axis must be x or y")

        violations = []
        for room in context.room_variables.values():
            if room.room.room_type not in room_types:
                continue
            preferred, other = (
                (room.width, room.length) if axis == "x" else (room.length, room.width)
            )
            violation = context.model.NewBoolVar(context.new_name("orientation_violation"))
            # Exact binary penalty for present rooms. Squares satisfy either axis.
            # An absent optional room contributes zero and imposes no geometry rule.
            context.model.Add(preferred < other).OnlyEnforceIf([room.present, violation])
            context.model.Add(preferred >= other).OnlyEnforceIf([room.present, violation.Not()])
            context.model.Add(violation == 0).OnlyEnforceIf(room.present.Not())
            violations.append(violation)

        if not violations:
            return 0
        if len(violations) == 1:
            return PENALTY_MAX * violations[0]
        return ceil_ratio(
            context, PENALTY_MAX * sum(violations), len(violations), PENALTY_MAX
        )
