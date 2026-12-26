from __future__ import annotations

from itertools import combinations
from typing import TYPE_CHECKING, Any

from ...domain import OpeningPurpose, OpeningType, RoomId, RoomType, WallKind
from ..domain import physical_wall_key

if TYPE_CHECKING:
    from ..model import OpeningModelContext


class SharedPlacementConstraint:
    constraint_id = "shared_placement"

    def apply(self, context: OpeningModelContext) -> None:
        for variables in context.variables_by_demand.values():
            context.model.Add(sum(item.selected for item in variables) <= 1)

        for wall_id, variables in context.variables_by_wall.items():
            context.model.AddNoOverlap([item.interval for item in variables])
            for left, right in combinations(variables, 2):
                if left.demand.id == right.demand.id:
                    continue
                if OpeningType.WINDOW not in {
                    left.demand.opening_type,
                    right.demand.opening_type,
                }:
                    continue
                grouped = (context.config.policy.group_windows_by_wall
                           and left.demand.feature_id == right.demand.feature_id == "windows"
                           and left.demand.room_ids == right.demand.room_ids)
                if grouped:
                    context.model.Add(left.end <= right.start).OnlyEnforceIf([left.selected, right.selected])
                    between = [item.selected.Not() for item in variables
                               if item.demand.feature_id == "windows"
                               and item.demand.room_ids == left.demand.room_ids
                               and context.demands.index(left.demand) < context.demands.index(item.demand) < context.demands.index(right.demand)]
                    context.model.Add(right.start <= left.end + context.prepared.scale).OnlyEnforceIf(
                        [left.selected, right.selected, *between])
                    continue
                if context.window_spacing == 0:
                    continue
                order = context.model.NewBoolVar(
                    context.new_name("spacing_order", wall_id)
                )
                gap = context.window_spacing
                context.model.Add(left.end + gap <= right.start).OnlyEnforceIf(
                    [left.selected, right.selected, order]
                )
                context.model.Add(right.end + gap <= left.start).OnlyEnforceIf(
                    [left.selected, right.selected, order.Not()]
                )

        lines: dict[tuple, list[Any]] = {}
        for item in context.all_variables:
            lines.setdefault((item.wall.orientation, item.wall.fixed_coordinate), []).append(item)
        for left, right in (pair for line in lines.values() for pair in combinations(line, 2)):
            if (
                left.wall.id == right.wall.id
                or left.demand.id == right.demand.id
            ):
                continue
            if OpeningType.WINDOW not in {
                left.demand.opening_type,
                right.demand.opening_type,
            }:
                continue
            if left.wall.start > right.wall.start:
                left, right = right, left
            if left.wall.start + left.wall.length + context.window_spacing <= right.wall.start:
                continue
            context.model.Add(
                left.wall.start + left.end + context.window_spacing
                <= right.wall.start + right.start
            ).OnlyEnforceIf([left.selected, right.selected])

        if context.config.objective.strategy == "coverage":
            window_demands: dict[RoomId, list[Any]] = {}
            for demand in context.demands:
                if demand.opening_type is OpeningType.WINDOW:
                    selected = sum(item.selected for item in context.variables_by_demand.get(demand.id, ()))
                    window_demands.setdefault(demand.room_ids[0], []).append(selected)
            for selections in window_demands.values():
                for previous, following in zip(selections, selections[1:], strict=False):
                    context.model.Add(following <= previous)

        if context.config.policy.group_windows_by_wall:
            groups: dict[RoomId, dict[str, list[Any]]] = {}
            for item in context.all_variables:
                if item.demand.opening_type is OpeningType.WINDOW:
                    groups.setdefault(item.demand.room_ids[0], {}).setdefault(item.wall.id, []).append(item.selected)
            for room_id, walls in groups.items():
                selectors = []
                for wall_id, selections in walls.items():
                    active = context.model.NewBoolVar(context.new_name("window_group", room_id, wall_id))
                    context.model.AddMaxEquality(active, selections)
                    selectors.append(active)
                context.model.Add(sum(selectors) <= 1)

        main = [
            item
            for item in context.all_variables
            if item.demand.purpose is OpeningPurpose.MAIN_ENTRANCE
        ]
        if main:
            context.model.Add(sum(item.selected for item in main) <= 1)


class RoomDoorLimitConstraint:
    constraint_id = "room_door_limits"

    def apply(self, context: OpeningModelContext) -> None:
        demand_selected = {
            demand.id: sum(
                item.selected for item in context.variables_by_demand.get(demand.id, ())
            )
            for demand in context.demands
        }
        room_incident: dict[RoomId, list[Any]] = {}
        normal_incident: dict[RoomId, list[Any]] = {}
        for demand in context.demands:
            if demand.opening_type is not OpeningType.DOOR or len(demand.room_ids) != 2:
                continue
            selected = demand_selected[demand.id]
            for room_id in demand.room_ids:
                room_type = context.prepared.rooms_by_id[room_id].room_type
                other_id = next(value for value in demand.room_ids if value != room_id)
                other_type = context.prepared.rooms_by_id[other_id].room_type
                special = (room_type, other_type) in {
                    (RoomType.BEDROOM, RoomType.ATTACHED_BATHROOM),
                    (RoomType.KITCHEN, RoomType.DINING_ROOM),
                }
                if not special:
                    normal_incident.setdefault(room_id, []).append(selected)
                room_incident.setdefault(room_id, []).append(selected)

        wall_caps = dict(context.config.policy.room_wall_passage_caps)
        by_wall: dict[tuple, list[Any]] = {}
        all_incident: dict[RoomId, list[Any]] = {}
        for item in context.all_variables:
            if item.demand.opening_type is not OpeningType.DOOR:
                continue
            for room_id in item.wall.room_ids:
                all_incident.setdefault(room_id, []).append(item.selected)
                if context.prepared.rooms_by_id[room_id].room_type in wall_caps:
                    key = (room_id, physical_wall_key(context.prepared, item.wall, room_id))
                    by_wall.setdefault(key, []).append(item.selected)
        for (room_id, _), selections in by_wall.items():
            context.model.Add(sum(selections) <= wall_caps[context.prepared.rooms_by_id[room_id].room_type])

        caps = context.config.policy.cap_by_room_type
        if context.config.policy.strict_passage_caps:
            for room_id, terms in all_incident.items():
                room_type = context.prepared.rooms_by_id[room_id].room_type
                if not (room_type is RoomType.DINING_ROOM and room_type not in caps
                        and context.config.policy.prefer_dining_hallway_cased_opening_per_wall):
                    context.model.Add(sum(terms) <= caps.get(room_type, 10))
        for room_id, terms in room_incident.items():
            room = context.prepared.rooms_by_id[room_id]
            allowance = sum(
                demand_selected[demand.id]
                for demand in context.demands
                if len(demand.room_ids) == 2
                and room_id in demand.room_ids
                and (
                    room.room_type,
                    context.prepared.rooms_by_id[
                        next(value for value in demand.room_ids if value != room_id)
                    ].room_type,
                )
                in {
                    (RoomType.BEDROOM, RoomType.ATTACHED_BATHROOM),
                    (RoomType.KITCHEN, RoomType.DINING_ROOM),
                }
            )
            context.model.Add(allowance <= 1)
            if not (room.room_type is RoomType.DINING_ROOM and room_type not in caps
                        and context.config.policy.prefer_dining_hallway_cased_opening_per_wall):
                context.model.Add(sum(terms) <= caps.get(room.room_type, 10) + allowance)
        for room_id, terms in normal_incident.items():
            cap = dict(context.config.policy.normal_connection_caps).get(
                context.prepared.rooms_by_id[room_id].room_type
            )
            if cap is not None:
                context.model.Add(sum(terms) <= cap)


def _require_living_hallway_connectivity(context: OpeningModelContext) -> None:
    """Require selected openings, not merely touching room boundaries."""
    rooms = context.prepared.rooms_by_id
    living = {room_id for room_id, room in rooms.items() if room.room_type is RoomType.LIVING_ROOM}
    halls = {room_id for room_id, room in rooms.items() if room.room_type is RoomType.HALLWAY}
    if not halls:
        return

    # Keep the full access graph unchanged. Only this additional requirement
    # ignores edges involving any room other than a hallway or living room.
    neighbors: dict[RoomId, dict[RoomId, list[Any]]] = {hall: {} for hall in sorted(halls)}
    for item in context.all_variables:
        if (
            item.demand.opening_type is not OpeningType.DOOR
            or item.wall.kind is not WallKind.SHARED
            or len(item.wall.room_ids) != 2
        ):
            continue
        left, right = item.wall.room_ids
        for hall, other in ((left, right), (right, left)):
            if hall in halls and (other in halls or other in living):
                neighbors[hall].setdefault(other, []).append(item.selected)

    # Direct witnesses are true exactly when a real living-hall opening is
    # selected. Reusing them prevents circular hallway chains satisfying access.
    direct: dict[RoomId, Any] = {}
    for hall, connections in neighbors.items():
        candidates = [
            selected for other, selections in connections.items()
            if other in living for selected in selections
        ]
        witness = context.model.NewBoolVar(context.new_name("hallway_direct_living", hall))
        if candidates:
            context.model.AddMaxEquality(witness, candidates)
        else:
            context.model.Add(witness == 0)
        direct[hall] = witness

    for hall, connections in neighbors.items():
        routes = [direct[hall]]
        for other, candidates in connections.items():
            if other not in halls:
                continue
            via = context.model.NewBoolVar(context.new_name("hallway_via_hall", hall, other))
            context.model.AddBoolOr(candidates).OnlyEnforceIf(via)
            context.model.AddImplication(via, direct[other])
            routes.append(via)
        context.model.AddBoolOr(routes)


class RequiredRoomAccessConstraint:
    """Require a main entrance and graph connectivity for configured room types.

    A single-commodity flow originates from the selected main entrance and must
    deliver one unit to every room whose type is listed in
    `required_access_room_types`. Selected shared-wall doors are the only edges
    that can carry that flow, so a room cannot satisfy the rule with an isolated
    or purely local door connection. An opt-in hallway rule additionally limits
    valid living-to-hallway routes to a direct opening or one intermediary hall.
    """

    constraint_id = "required_room_access"

    def apply(self, context: OpeningModelContext) -> None:
        rooms = context.prepared.rooms_by_id
        if not rooms:
            return

        if context.config.policy.require_living_hallway_connectivity:
            _require_living_hallway_connectivity(context)

        main_variables = [
            item
            for item in context.all_variables
            if item.demand.opening_type is OpeningType.DOOR
            and item.demand.purpose is OpeningPurpose.MAIN_ENTRANCE
        ]
        context.model.Add(sum(item.selected for item in main_variables) == 1)

        secondary_variables = [
            item
            for item in context.all_variables
            if item.demand.purpose is OpeningPurpose.SECONDARY_ENTRANCE
        ]
        secondary_count = sum(item.selected for item in secondary_variables)
        if context.config.policy.secondary_entrance_required:
            context.model.Add(secondary_count == 1)
        else:
            context.model.Add(secondary_count <= 1)

        required_types = set(context.config.policy.required_access_room_types)
        required_room_ids = {
            room_id
            for room_id, room in rooms.items()
            if room.room_type in required_types
        }
        required_count = len(required_room_ids) + 1

        incoming: dict[RoomId, list[Any]] = {room_id: [] for room_id in rooms}
        outgoing: dict[RoomId, list[Any]] = {room_id: [] for room_id in rooms}
        edges: dict[tuple[RoomId, RoomId], list[Any]] = {}

        for item in context.all_variables:
            if item.demand.opening_type is not OpeningType.DOOR:
                continue

            if item.wall.kind is WallKind.SHARED and len(item.wall.room_ids) == 2:
                first, second = sorted(item.wall.room_ids, key=str)
                pair = (first, second)
                edges.setdefault(pair, []).append(item.selected)

            if item.demand.purpose is OpeningPurpose.MAIN_ENTRANCE:
                root_room_ids = (
                    item.wall.room_ids if item.wall.room_ids else item.demand.room_ids
                )
                for room_id in root_room_ids:
                    if room_id not in rooms:
                        continue
                    source_flow = context.model.NewIntVar(
                        0,
                        required_count,
                        context.new_name("entry_flow", room_id, item.option.id),
                    )
                    context.model.Add(source_flow <= required_count * item.selected)
                    incoming[room_id].append(source_flow)

        for (left_id, right_id), selections in edges.items():
            left_to_right = context.model.NewIntVar(0, required_count, context.new_name("access_flow", left_id, right_id))
            right_to_left = context.model.NewIntVar(0, required_count, context.new_name("access_flow", right_id, left_id))
            context.model.Add(left_to_right + right_to_left <= required_count * sum(selections))
            outgoing[left_id].append(left_to_right)
            incoming[right_id].append(left_to_right)
            outgoing[right_id].append(right_to_left)
            incoming[left_id].append(right_to_left)

        for room_id in rooms:
            consumption = (1 if room_id in required_room_ids else 0) + sum(
                item.selected
                for item in secondary_variables
                if item.wall.room_ids[0] == room_id
            )
            context.model.Add(
                sum(incoming[room_id]) - sum(outgoing[room_id]) == consumption
            )
