from __future__ import annotations

from ....domain import RoomType
from ...model import ModelContext
from ..base import ConstraintSettings, require_room_types
from ..geometry import adjacency_literal, exact_or_literal


class HallwayConnectivityConstraint:
    key = "hallway_connectivity"
    supports_assumptions = True

    def apply(
        self,
        context: ModelContext,
        settings: ConstraintSettings,
    ) -> None:
        hallway_types = set(
            require_room_types(
                settings.get("hallway_room_types", (RoomType.HALLWAY,)),
                "hallway_connectivity.hallway_room_types",
            )
        )
        anchor_types = set(
            require_room_types(
                settings.get("anchor_room_types", (RoomType.LIVING_ROOM,)),
                "hallway_connectivity.anchor_room_types",
            )
        )
        minimum_overlap = max(
            1,
            context.problem.scale.minimum_length(
                float(settings.get("minimum_overlap", 10))
            ),
        )

        all_rooms = tuple(context.room_variables.values())
        hallways = [room for room in all_rooms if room.room.room_type in hallway_types]
        anchors = [room for room in all_rooms if room.room.room_type in anchor_types]
        destinations = [
            room
            for room in all_rooms
            if room.room.room_type not in hallway_types | anchor_types
        ]

        direct = {
            hallway.room.id_key: exact_or_literal(
                context,
                (adjacency_literal(context, hallway, anchor, minimum_overlap)
                 for anchor in anchors if anchor.room.id_key != hallway.room.id_key),
                "hallway_anchor",
            )
            for hallway in hallways
        }
        for hallway in hallways:
            anchor_options = [direct[hallway.room.id_key]]
            for other in hallways:
                if other is hallway:
                    continue
                via = context.model.NewBoolVar(context.new_name("hallway_anchor_path"))
                context.model.AddBoolAnd([
                    adjacency_literal(context, hallway, other, minimum_overlap),
                    direct[other.room.id_key],
                ]).OnlyEnforceIf(via)
                anchor_options.append(via)
            destination_options = [
                adjacency_literal(context, hallway, destination, minimum_overlap)
                for destination in destinations
                if destination.room.id_key != hallway.room.id_key
            ]

            context.require(context.model.AddBoolOr(anchor_options)).OnlyEnforceIf(hallway.present)
            context.require(context.model.AddBoolOr(destination_options)).OnlyEnforceIf(hallway.present)
