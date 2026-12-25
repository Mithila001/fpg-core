from __future__ import annotations

from ...domain import OpeningPurpose, OpeningType, RoomType
from ..config import FloorPlanOpeningsConfig
from ..domain import OpeningDemand, PlacementOption
from ...domain import PreparedFloorPlan, WallKind


class ExteriorDoorFeature:
    feature_id = "exterior_doors"

    def build_demands(
        self,
        prepared: PreparedFloorPlan,
        config: FloorPlanOpeningsConfig,
    ) -> tuple[OpeningDemand, ...]:
        main_policy = config.main_entrance_policy
        secondary_policy = config.secondary_entrance_policy
        main_clearance = round((main_policy.minimum_clearance if main_policy else config.geometry.corner_clearance) * prepared.scale)
        main_width = round((main_policy.door_width if main_policy else config.dimensions.door_width) * prepared.scale)
        secondary_clearance = round((secondary_policy.minimum_clearance if secondary_policy else config.geometry.corner_clearance) * prepared.scale)
        secondary_width = round((secondary_policy.door_width if secondary_policy else config.dimensions.door_width) * prepared.scale)
        exterior = [wall for wall in prepared.walls if wall.kind is WallKind.EXTERIOR]
        demands: list[OpeningDemand] = []

        has_veranda = any(
            room.room_type is RoomType.VERANDA for room in prepared.rooms_by_id.values()
        )
        if has_veranda:
            veranda_policy = config.door_policy(
                (RoomType.LIVING_ROOM, RoomType.VERANDA), OpeningPurpose.MAIN_ENTRANCE, shared=True
            )
            assert veranda_policy is not None
            minimum = round(veranda_policy.minimum_shared_wall * prepared.scale)
            has_veranda_connection = any(
                wall.kind is WallKind.SHARED
                and wall.length >= minimum
                and {
                    prepared.rooms_by_id[room_id].room_type for room_id in wall.room_ids
                }
                == {RoomType.LIVING_ROOM, RoomType.VERANDA}
                for wall in prepared.walls
            )
            if not has_veranda_connection:
                demands.append(
                    OpeningDemand(
                        id="main_entrance",
                        feature_id=self.feature_id,
                        opening_type=OpeningType.DOOR,
                        purpose=OpeningPurpose.MAIN_ENTRANCE,
                        room_ids=(),
                        options=(),
                        objective_tier="main_entrance",
                        category="main_entrance",
                    )
                )
        if not has_veranda and prepared.rooms_by_id:
            side_priority = {
                side: index
                for index, side in enumerate(config.policy.main_side_priority)
            }
            options: list[PlacementOption] = []
            for index, wall in enumerate(exterior):
                usable = wall.length - 2 * main_clearance
                if usable <= 0 or (main_policy is not None and usable < main_width):
                    continue
                if wall.exterior_side is None:
                    continue
                room = prepared.rooms_by_id[wall.room_ids[0]]
                if config.policy.main_entrance_room_types and room.room_type not in config.policy.main_entrance_room_types:
                    continue
                room_rank = 0 if room.room_type is RoomType.LIVING_ROOM else 1
                side_rank = side_priority[wall.exterior_side.value]
                width = min(main_width, usable)
                options.append(
                    PlacementOption(
                        id=f"main:{index}:{wall.id}",
                        wall_id=wall.id,
                        width=width,
                        preference_rank=room_rank * 4 + side_rank,
                        undersized=width < main_width,
                    )
                )
            demands.append(
                OpeningDemand(
                    id="main_entrance",
                    feature_id=self.feature_id,
                    opening_type=OpeningType.DOOR,
                    purpose=OpeningPurpose.MAIN_ENTRANCE,
                    room_ids=(),
                    options=tuple(options),
                    objective_tier="main_entrance",
                    category="main_entrance",
                )
            )

        eligible_rooms = {
            room.id
            for room in prepared.rooms_by_id.values()
            if room.room_type in {RoomType.KITCHEN, RoomType.HALLWAY}
            and room.room_type in config.policy.secondary_room_priority
        }
        if prepared.rooms_by_id:
            room_priority = {
                room_type: index
                for index, room_type in enumerate(config.policy.secondary_room_priority)
            }
            side_priority = {
                side: index
                for index, side in enumerate(config.policy.secondary_side_priority)
            }
            options = []
            for index, wall in enumerate(exterior):
                if wall.room_ids[0] not in eligible_rooms:
                    continue
                usable = wall.length - 2 * secondary_clearance
                if usable < secondary_width:
                    continue
                if wall.exterior_side is None:
                    continue
                room = prepared.rooms_by_id[wall.room_ids[0]]
                options.append(
                    PlacementOption(
                        id=f"secondary:{index}:{wall.id}",
                        wall_id=wall.id,
                        width=secondary_width,
                        preference_rank=(
                            side_priority[wall.exterior_side.value] * len(room_priority)
                            + room_priority[room.room_type]
                        ),
                    )
                )
            demands.append(
                OpeningDemand(
                    id="secondary_entrance",
                    feature_id=self.feature_id,
                    opening_type=OpeningType.DOOR,
                    purpose=OpeningPurpose.SECONDARY_ENTRANCE,
                    room_ids=(),
                    options=tuple(options),
                    objective_tier="secondary_entrance",
                    category="secondary_entrance",
                )
            )
        return tuple(demands)
