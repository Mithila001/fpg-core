from __future__ import annotations

from ....domain import RoomType
from ...model import ModelContext
from ..base import ConstraintSettings, require_room_types
from .h_hallway_shared_wall import _interval_overlap


class HallwayParallelOverlapConstraint:
    """Cap projected overlap of parallel hallway pairs, including offset pairs."""

    key = "hallway_parallel_overlap"
    supports_assumptions = True

    def apply(self, context: ModelContext, settings: ConstraintSettings) -> None:
        types = set(
            require_room_types(
                settings.get("hallway_room_types", (RoomType.HALLWAY,)),
                "hallway_parallel_overlap.hallway_room_types",
            )
        )
        horizontal_cap = context.problem.scale.maximum_length(
            float(settings.get("horizontal_max_overlap", 40))
        )
        vertical_cap = context.problem.scale.maximum_length(
            float(settings.get("vertical_max_overlap", 30))
        )
        hallways = [
            r for r in context.room_variables.values() if r.room.room_type in types
        ]
        if len(hallways) < 2:
            return
        orientations = []
        for hallway in hallways:
            horizontal = context.model.NewBoolVar(context.new_name("horizontal", hallway.room.id_key))
            context.model.Add(hallway.width >= hallway.length).OnlyEnforceIf(horizontal)
            context.model.Add(hallway.width < hallway.length).OnlyEnforceIf(horizontal.Not())
            orientations.append(horizontal)
        for i, first in enumerate(hallways):
            for j in range(i + 1, len(hallways)):
                second = hallways[j]
                fh, sh = orientations[i], orientations[j]
                ox = _interval_overlap(
                    context,
                    first.x,
                    first.x_end,
                    second.x,
                    second.x_end,
                    context.problem.floor.width,
                    "parallel_x_overlap",
                    first,
                    second,
                )
                oy = _interval_overlap(
                    context,
                    first.y,
                    first.y_end,
                    second.y,
                    second.y_end,
                    context.problem.floor.length,
                    "parallel_y_overlap",
                    first,
                    second,
                )
                context.require(context.model.Add(ox <= horizontal_cap)).OnlyEnforceIf([fh, sh])
                context.require(context.model.Add(oy <= vertical_cap)).OnlyEnforceIf([fh.Not(), sh.Not()])
