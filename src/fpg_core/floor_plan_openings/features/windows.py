from __future__ import annotations

from ...domain import (
    AnalyzedWall,
    OpeningPurpose,
    OpeningType,
    PreparedFloorPlan,
    RoomId,
    RoomType,
    WallKind,
)
from ..config import FloorPlanOpeningsConfig
from ..domain import (
    OpeningDemand,
    PlacementOption,
)


def eligible_window_walls(
    prepared: PreparedFloorPlan, config: FloorPlanOpeningsConfig, room_id: RoomId
) -> tuple[AnalyzedWall, ...]:
    room = prepared.rooms_by_id[room_id]
    if room.room_type not in config.policy.window_room_types:
        return ()
    walls = []
    for wall in prepared.walls:
        if room_id not in wall.room_ids:
            continue
        if wall.kind is WallKind.EXTERIOR:
            if room.room_type is RoomType.HALLWAY and wall.length < round(
                config.policy.hallway_minimum_window_exposure * prepared.scale
            ):
                continue
            walls.append(wall)
        elif (
            config.policy.living_veranda_windows
            and room.room_type is RoomType.LIVING_ROOM
            and {prepared.rooms_by_id[value].room_type for value in wall.room_ids}
            == {RoomType.LIVING_ROOM, RoomType.VERANDA}
        ):
            walls.append(wall)
    return tuple(walls)


class WindowFeature:
    feature_id = "windows"

    def build_demands(
        self,
        prepared: PreparedFloorPlan,
        config: FloorPlanOpeningsConfig,
    ) -> tuple[OpeningDemand, ...]:
        side_priority = {
            side: index for index, side in enumerate(config.policy.window_side_priority)
        }
        demands: list[OpeningDemand] = []
        eligible = sorted(
            (
                room
                for room in prepared.rooms_by_id.values()
                if room.room_type in config.policy.window_room_types
            ),
            key=lambda room: str(room.id),
        )
        for room in eligible:
            policy = config.window_policy(room.room_type)
            width = round(policy.width * prepared.scale)
            clearance = round(policy.minimum_clearance * prepared.scale)
            options: list[PlacementOption] = []
            for index, wall in enumerate(eligible_window_walls(prepared, config, room.id)):
                if wall.length - 2 * clearance < width:
                    continue
                options.append(
                    PlacementOption(
                        id=f"window:{room.id!s}:{index}:{wall.id}",
                        wall_id=wall.id,
                        width=width,
                        preference_rank=side_priority[wall.exterior_side.value] if wall.exterior_side else 0,
                    )
                )
            for number in range(policy.target_count):
                demands.append(
                    OpeningDemand(
                        id=f"window:{room.id!s}:{number}",
                        feature_id=self.feature_id,
                        opening_type=OpeningType.WINDOW,
                        purpose=OpeningPurpose.DAYLIGHT,
                        room_ids=(room.id,),
                        options=tuple(options),
                        objective_tier="window" if number == 0 else "other_interior",
                        category="window",
                    )
                )
        return tuple(demands)
