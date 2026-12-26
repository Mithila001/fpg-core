from __future__ import annotations

from dataclasses import replace

from ...domain import (
    OpeningPurpose,
    OpeningType,
    PreparedFloorPlan,
    RoomId,
    RoomType,
    WallKind,
)
from ..config import FloorPlanOpeningsConfig
from ..domain import OpeningDemand, PlacementOption


class InteriorDoorFeature:
    feature_id = "interior_doors"

    @staticmethod
    def _allowed(
        left: RoomType,
        right: RoomType,
        config: FloorPlanOpeningsConfig,
    ) -> bool:
        pair = frozenset((left, right))
        return any(
            pair == frozenset(configured)
            for configured in config.policy.allowed_room_pairs
        )

    @staticmethod
    def _purpose(room_types: tuple[RoomType, ...], config: FloorPlanOpeningsConfig) -> OpeningPurpose:
        pair = frozenset(room_types)
        if pair == {RoomType.LIVING_ROOM, RoomType.VERANDA}:
            return OpeningPurpose.MAIN_ENTRANCE
        if any(pair == frozenset(allowed) for allowed in config.policy.cased_opening_pairs):
            return OpeningPurpose.CASED_OPENING
        return OpeningPurpose.ROOM_CONNECTION

    def build_demands(
        self,
        prepared: PreparedFloorPlan,
        config: FloorPlanOpeningsConfig,
    ) -> tuple[OpeningDemand, ...]:
        candidates = []
        for wall in prepared.walls:
            if wall.kind is not WallKind.SHARED:
                continue
            left = prepared.rooms_by_id[wall.room_ids[0]]
            right = prepared.rooms_by_id[wall.room_ids[1]]
            if RoomType.ATTACHED_BATHROOM in (left.room_type, right.room_type) and {
                left.room_type,
                right.room_type,
            } != {RoomType.BEDROOM, RoomType.ATTACHED_BATHROOM}:
                continue
            room_types = (left.room_type, right.room_type)
            policy = config.door_policy(room_types, self._purpose(room_types, config), shared=True)
            assert policy is not None
            if wall.length >= round(
                policy.minimum_shared_wall * prepared.scale
            ) and self._allowed(left.room_type, right.room_type, config):
                candidates.append((wall, left, right))

        connection_types: dict[RoomId, set[RoomType]] = {}
        preferred_types = {
            RoomType.BEDROOM,
            RoomType.KITCHEN,
            RoomType.BATHROOM,
            RoomType.GARAGE,
        }
        for _, left, right in candidates:
            if left.room_type in preferred_types and right.room_type in {
                RoomType.HALLWAY,
                RoomType.LIVING_ROOM,
            }:
                connection_types.setdefault(left.id, set()).add(right.room_type)
            if right.room_type in preferred_types and left.room_type in {
                RoomType.HALLWAY,
                RoomType.LIVING_ROOM,
            }:
                connection_types.setdefault(right.id, set()).add(left.room_type)

        has_veranda = any(
            room.room_type is RoomType.VERANDA for room in prepared.rooms_by_id.values()
        )
        demands: list[OpeningDemand] = []
        for index, (wall, left, right) in enumerate(candidates):
            pair = frozenset((left.room_type, right.room_type))
            purpose = self._purpose((left.room_type, right.room_type), config)
            category = "other_interior"
            tier = "other_interior"
            if has_veranda and pair == frozenset(
                (RoomType.LIVING_ROOM, RoomType.VERANDA)
            ):
                purpose = OpeningPurpose.MAIN_ENTRANCE
                category = "main_entrance"
                tier = "main_entrance"
            elif pair == frozenset((RoomType.BEDROOM, RoomType.ATTACHED_BATHROOM)):
                category = "attached_bathroom"
                tier = "attached_bathroom"
            elif pair == frozenset((RoomType.KITCHEN, RoomType.DINING_ROOM)):
                category = "kitchen_dining"
            elif pair == frozenset((RoomType.BATHROOM, RoomType.HALLWAY)):
                category = "bathroom_hallway"
                tier = "bathroom_hallway"
            else:
                ordinary_room = None
                if left.room_type is RoomType.HALLWAY:
                    ordinary_room = right
                elif right.room_type is RoomType.HALLWAY:
                    ordinary_room = left
                if ordinary_room is not None and {
                    RoomType.HALLWAY,
                    RoomType.LIVING_ROOM,
                }.issubset(connection_types.get(ordinary_room.id, set())):
                    category = "preferred_hallway"
                    tier = "preferred_hallway"

            policy = config.door_policy((left.room_type, right.room_type), purpose, shared=True)
            assert policy is not None
            width = round(policy.door_width * prepared.scale)
            clearance = round(policy.minimum_clearance * prepared.scale)
            usable = wall.length - 2 * clearance
            widths: tuple[int, ...] = (width,) if usable >= width else ()
            if purpose is OpeningPurpose.CASED_OPENING:
                minimum = round(config.cased_opening_width_range[0] * prepared.scale)
                # Prefer the configured width; smaller candidates leave space for other openings.
                maximum = round(config.cased_opening_width_range[1] * prepared.scale)
                clearance_width = (
                    min(width, maximum, wall.length - 2 * round(
                        policy.desired_minimum_clearance * prepared.scale
                    ))
                    if policy.desired_minimum_clearance is not None else None
                )
                widths = tuple(dict.fromkeys(
                    v for v in (min(width, usable), minimum, min(maximum, usable), clearance_width)
                    if v is not None and minimum <= v <= usable
                ))
            options = tuple(
                PlacementOption(
                    id=f"interior:{index}:{wall.id}:{candidate_width}",
                    wall_id=wall.id,
                    width=candidate_width,
                    preference_rank=abs(width - candidate_width) // prepared.scale,
                )
                for candidate_width in widths
            )
            demands.append(
                OpeningDemand(
                    id=f"interior:{index}:{wall.id}",
                    feature_id=self.feature_id,
                    opening_type=OpeningType.DOOR,
                    purpose=purpose,
                    room_ids=wall.room_ids,
                    options=options,
                    objective_tier=tier,
                    category=category,
                )
            )
        if not config.policy.prevent_duplicate_connections:
            return tuple(demands)
        grouped: dict[tuple[tuple[RoomId, ...], str | None], OpeningDemand] = {}
        for demand in demands:
            per_wall = (
                demand.purpose is OpeningPurpose.CASED_OPENING
                and (
                    config.policy.prefer_living_hallway_cased_opening_per_wall
                    and {prepared.rooms_by_id[r].room_type for r in demand.room_ids}
                    == {RoomType.LIVING_ROOM, RoomType.HALLWAY}
                    or config.policy.prefer_dining_hallway_cased_opening_per_wall
                    and {prepared.rooms_by_id[r].room_type for r in demand.room_ids}
                    == {RoomType.DINING_ROOM, RoomType.HALLWAY}
                )
            )
            # The analyzer already merges contiguous collinear spans with the
            # same owners. Each original demand represents one distinct span.
            key = (demand.room_ids, demand.id if per_wall else None)
            previous = grouped.get(key)
            grouped[key] = (
                replace(previous, options=previous.options + demand.options)
                if previous
                else demand
            )
        return tuple(grouped.values())
