from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from ortools.sat.python import cp_model

from ..domain import (
    AnalyzedWall,
    OpeningPurpose,
    OpeningType,
    PreparedFloorPlan,
    RoomId,
    RoomType,
    WallKind,
    WallOrientation,
)
from .config import FloorPlanOpeningsConfig
from .constraints import OPENING_CONSTRAINT_TYPES
from .constraints.base import OpeningConstraint
from .domain import (
    OpeningDemand,
    PlacementOption,
    physical_wall_key,
)
from .exceptions import OpeningConfigurationError
from .registry import OpeningFeatureRegistry


@dataclass(slots=True)
class PlacementVariables:
    demand: OpeningDemand
    option: PlacementOption
    wall: AnalyzedWall
    selected: Any
    start: Any
    end: Any
    interval: Any
    position_cost: Any
    option_cost: int
    clearance_deficit: Any
    desired_clearance_deficit: Any
    window_clearance_deficit: Any


@dataclass(slots=True)
class OpeningModelContext:
    model: Any
    prepared: PreparedFloorPlan
    config: FloorPlanOpeningsConfig
    demands: tuple[OpeningDemand, ...]
    all_variables: list[PlacementVariables] = field(default_factory=list)
    variables_by_demand: dict[str, list[PlacementVariables]] = field(
        default_factory=lambda: defaultdict(list)
    )
    variables_by_wall: dict[str, list[PlacementVariables]] = field(
        default_factory=lambda: defaultdict(list)
    )
    applied_constraints: list[str] = field(default_factory=list)
    objective_terms: list[str] = field(default_factory=list)
    _counter: int = 0

    @property
    def window_spacing(self) -> int:
        return round(self.config.geometry.window_spacing * self.prepared.scale)

    def new_name(self, prefix: str, *parts: object) -> str:
        self._counter += 1
        suffix = "_".join(str(part).replace(":", "_") for part in parts)
        return f"{prefix}_{suffix}_{self._counter}"


@dataclass(frozen=True, slots=True)
class BuiltOpeningModel:
    context: OpeningModelContext
    has_objective: bool
    secondary_objective: Any
    clearance_deficits: tuple[Any, ...]


def _build_demands(
    prepared: PreparedFloorPlan,
    config: FloorPlanOpeningsConfig,
    registry: OpeningFeatureRegistry,
) -> tuple[OpeningDemand, ...]:
    demands: list[OpeningDemand] = []
    for feature_id in config.enabled_features:
        demands.extend(registry.resolve(feature_id).build_demands(prepared, config))
    ids = [demand.id for demand in demands]
    if len(ids) != len(set(ids)):
        raise OpeningConfigurationError("opening demand IDs must be unique")
    return tuple(demands)


def _room_corner_axes(
    context: OpeningModelContext,
    wall: AnalyzedWall,
    room_id: RoomId,
) -> tuple[int, ...]:
    room = context.prepared.rooms_by_id[room_id]
    scale = context.prepared.scale
    points = room.boundary.points
    coordinates: set[int] = set()

    for index, first in enumerate(points):
        second = points[(index + 1) % len(points)]
        x1, y1 = round(first.x * scale), round(first.y * scale)
        x2, y2 = round(second.x * scale), round(second.y * scale)

        if wall.orientation is WallOrientation.HORIZONTAL:
            if y1 != wall.fixed_coordinate or y2 != wall.fixed_coordinate:
                continue
            edge_start, edge_end = sorted((x1, x2))
        else:
            if x1 != wall.fixed_coordinate or x2 != wall.fixed_coordinate:
                continue
            edge_start, edge_end = sorted((y1, y2))

        if min(edge_end, wall.end) <= max(edge_start, wall.start):
            continue
        coordinates.update((edge_start, edge_end))

    return tuple(sorted(coordinates))


def _endpoint_corner_distance(
    context: OpeningModelContext,
    wall: AnalyzedWall,
    room_id: RoomId,
    *,
    use_end: bool,
) -> int:
    corners = _room_corner_axes(context, wall, room_id)
    if not corners:
        return wall.length
    endpoint = wall.end if use_end else wall.start
    return min(abs(endpoint - corner) for corner in corners)


def _preferred_door_end(
    context: OpeningModelContext,
    demand: OpeningDemand,
    wall: AnalyzedWall,
) -> str:
    room_ids = tuple(
        room_id
        for room_id in (demand.room_ids or wall.room_ids)
        if room_id in context.prepared.rooms_by_id
    )
    if not room_ids:
        return "start"

    priority_by_type = context.config.policy.door_priority_by_room_type
    priorities = {
        room_id: priority_by_type.get(
            context.prepared.rooms_by_id[room_id].room_type,
            0,
        )
        for room_id in room_ids
    }
    levels = sorted(set(priorities.values()), reverse=True)

    def score(*, use_end: bool) -> tuple[int, ...]:
        return tuple(
            sum(
                _endpoint_corner_distance(
                    context,
                    wall,
                    room_id,
                    use_end=use_end,
                )
                for room_id in room_ids
                if priorities[room_id] == level
            )
            for level in levels
        )

    start_score = score(use_end=False)
    end_score = score(use_end=True)
    return "end" if end_score < start_score else "start"


def _create_position_cost(
    context: OpeningModelContext,
    demand: OpeningDemand,
    wall: AnalyzedWall,
    option: PlacementOption,
    selected: Any,
    start: Any,
    *,
    clearance: int,
    latest: int,
) -> Any:
    maximum_cost = wall.length
    position_cost = context.model.NewIntVar(
        0,
        maximum_cost,
        context.new_name("position_cost", option.id),
    )

    policy = (
        context.config.door_policy(
            tuple(context.prepared.rooms_by_id[room_id].room_type for room_id in wall.room_ids),
            demand.purpose, shared=wall.kind is WallKind.SHARED,
        )
        if demand.opening_type is OpeningType.DOOR else None
    )
    placement = policy.placement_preference if policy else "wall_end"
    threshold = policy.center_remaining_space_threshold if policy else None
    if (
        threshold is not None
        and wall.length - option.width <= threshold * context.prepared.scale
    ):
        placement = "center"
    rear_end = (
        context.config.secondary_entrance_prefer_rear_end
        and demand.purpose is OpeningPurpose.SECONDARY_ENTRANCE
        and wall.orientation is WallOrientation.VERTICAL
    )
    if demand.opening_type is OpeningType.DOOR and (placement == "wall_end" or rear_end):
        # Vertical wall coordinates increase towards the back (+Y).
        preferred_end = "end" if rear_end else _preferred_door_end(context, demand, wall)
        edge_deviation = context.model.NewIntVar(
            0,
            wall.length,
            context.new_name("edge_deviation", option.id),
        )
        if preferred_end == "end":
            context.model.Add(edge_deviation == latest - start)
        else:
            context.model.Add(edge_deviation == start - clearance)
        full_position_cost = edge_deviation
    elif policy is not None and placement == "wall_span":
        # Preserve one useful continuous wall remainder, without imposing a room corner.
        edge_deviation = context.model.NewIntVar(0, wall.length, context.new_name("wall_span", option.id))
        context.model.AddMinEquality(edge_deviation, [start, wall.length - start - option.width])
        full_position_cost = edge_deviation
    else:
        center_expression = 2 * start + option.width - wall.length
        center_deviation = context.model.NewIntVar(
            0,
            wall.length,
            context.new_name("center_deviation", option.id),
        )
        context.model.AddAbsEquality(center_deviation, center_expression)
        full_position_cost = center_deviation

    context.model.Add(position_cost == full_position_cost).OnlyEnforceIf(selected)
    context.model.Add(position_cost == 0).OnlyEnforceIf(selected.Not())
    return position_cost


def _create_variables(context: OpeningModelContext) -> None:
    walls = context.prepared.wall_by_id()
    for demand in context.demands:
        for option_index, option in enumerate(demand.options):
            wall = walls[option.wall_id]
            policy = (
                context.config.door_policy(
                    tuple(context.prepared.rooms_by_id[room_id].room_type for room_id in wall.room_ids),
                    demand.purpose, shared=wall.kind is WallKind.SHARED,
                )
                if demand.opening_type is OpeningType.DOOR else None
            )
            window_policy = (
                context.config.window_policy(
                    context.prepared.rooms_by_id[demand.room_ids[0]].room_type
                )
                if demand.opening_type is OpeningType.WINDOW
                else None
            )
            clearance = round(
                (
                    policy.minimum_clearance
                    if policy
                    else window_policy.minimum_clearance
                    if window_policy
                    else context.config.geometry.corner_clearance
                )
                * context.prepared.scale
            )
            latest = wall.length - clearance - option.width
            if latest < clearance:
                raise OpeningConfigurationError(
                    f"option {option.id!r} does not fit its analyzed wall"
                )
            selected = context.model.NewBoolVar(context.new_name("selected", option.id))
            start = context.model.NewIntVar(
                clearance, latest, context.new_name("start", option.id)
            )
            end = context.model.NewIntVar(
                clearance + option.width,
                wall.length - clearance,
                context.new_name("end", option.id),
            )
            context.model.Add(end == start + option.width)
            interval = context.model.NewOptionalIntervalVar(
                start,
                option.width,
                end,
                selected,
                context.new_name("interval", option.id),
            )
            position_cost = _create_position_cost(
                context,
                demand,
                wall,
                option,
                selected,
                start,
                clearance=clearance,
                latest=latest,
            )
            deficit = 0
            desired_deficit = 0
            window_deficit = 0
            if policy:
                preferred = round(policy.preferred_clearance * context.prepared.scale)
                deficits = []
                for distance in (start, wall.length - end):
                    raw = context.model.NewIntVar(
                        0,
                        preferred,
                        context.new_name("raw_clearance_deficit", option.id),
                    )
                    context.model.AddMaxEquality(raw, [0, preferred - distance])
                    active = context.model.NewIntVar(
                        0, preferred, context.new_name("clearance_deficit", option.id)
                    )
                    context.model.Add(active == raw).OnlyEnforceIf(selected)
                    context.model.Add(active == 0).OnlyEnforceIf(selected.Not())
                    deficits.append(active)
                deficit = sum(deficits)
                if policy.desired_minimum_clearance is not None:
                    desired = round(policy.desired_minimum_clearance * context.prepared.scale)
                    desired_parts = []
                    for distance in (start, wall.length - end):
                        raw = context.model.NewIntVar(
                            0, desired, context.new_name("raw_desired_clearance_deficit", option.id)
                        )
                        context.model.AddMaxEquality(raw, [0, desired - distance])
                        active = context.model.NewIntVar(
                            0, desired, context.new_name("desired_clearance_deficit", option.id)
                        )
                        context.model.Add(active == raw).OnlyEnforceIf(selected)
                        context.model.Add(active == 0).OnlyEnforceIf(selected.Not())
                        desired_parts.append(active)
                    desired_deficit = sum(desired_parts)
            if window_policy:
                preferred = round(
                    window_policy.preferred_clearance * context.prepared.scale
                )
                deficits = []
                for distance in (start, wall.length - end):
                    raw = context.model.NewIntVar(
                        0, preferred, context.new_name("window_raw_deficit", option.id)
                    )
                    context.model.AddMaxEquality(raw, [0, preferred - distance])
                    active = context.model.NewIntVar(
                        0, preferred, context.new_name("window_deficit", option.id)
                    )
                    context.model.Add(active == raw).OnlyEnforceIf(selected)
                    context.model.Add(active == 0).OnlyEnforceIf(selected.Not())
                    deficits.append(active)
                window_deficit = sum(deficits)
            variables = PlacementVariables(
                demand=demand,
                option=option,
                wall=wall,
                selected=selected,
                start=start,
                end=end,
                interval=interval,
                position_cost=position_cost,
                clearance_deficit=deficit,
                desired_clearance_deficit=desired_deficit,
                window_clearance_deficit=window_deficit,
                option_cost=(
                    option.preference_rank * (len(demand.options) + 1) + option_index
                ),
            )
            context.all_variables.append(variables)
            context.variables_by_demand[demand.id].append(variables)
            context.variables_by_wall[wall.id].append(variables)


def _apply_constraints(context: OpeningModelContext) -> None:
    constraints: dict[str, OpeningConstraint] = {
        constraint_type.constraint_id: constraint_type()
        for constraint_type in OPENING_CONSTRAINT_TYPES
    }
    for constraint_id in context.config.enabled_constraints:
        try:
            constraint = constraints[constraint_id]
        except KeyError as exc:
            raise OpeningConfigurationError(
                f"unknown opening constraint '{constraint_id}'"
            ) from exc
        constraint.apply(context)
        context.applied_constraints.append(constraint_id)


def _coverage_objective(context: OpeningModelContext) -> tuple[bool, Any]:
    """Prefer room daylight coverage and useful access without rewarding redundant passages."""
    scale = context.prepared.scale
    costs = []
    preference_bound = 0
    passage_terms = []
    secondary_terms = []
    dining_connections: dict[RoomId, list[Any]] = defaultdict(list)
    hallway_wall_connections: dict[str, list[Any]] = defaultdict(list)
    dining_hallway_walls: dict[tuple, list[Any]] = defaultdict(list)
    hallway_access: dict[RoomId, list[Any]] = defaultdict(list)
    for item in context.all_variables:
        if item.demand.opening_type is OpeningType.WINDOW:
            room_type = context.prepared.rooms_by_id[item.demand.room_ids[0]].room_type
            preferred = context.config.window_policy(room_type).preferred_clearance
        else:
            policy = context.config.door_policy(
                tuple(context.prepared.rooms_by_id[r].room_type for r in item.wall.room_ids),
                item.demand.purpose, shared=item.wall.kind is WallKind.SHARED,
            )
            preferred = policy.preferred_clearance if policy else 0.0
            if item.demand.purpose is OpeningPurpose.SECONDARY_ENTRANCE:
                secondary_terms.append(item.selected)
            elif item.demand.purpose is not OpeningPurpose.MAIN_ENTRANCE:
                passage_terms.append(item.selected)
            if (
                context.config.policy.prefer_living_dining_cased_opening
                and item.demand.purpose is OpeningPurpose.CASED_OPENING
                and len(item.wall.room_ids) == 2
            ):
                rooms = context.prepared.rooms_by_id
                left, right = item.wall.room_ids
                for dining, living in ((left, right), (right, left)):
                    if (
                        rooms[dining].room_type is RoomType.DINING_ROOM
                        and rooms[living].room_type is RoomType.LIVING_ROOM
                    ):
                        dining_connections[dining].append(item.selected)
            if (
                context.config.policy.prefer_living_hallway_cased_opening_per_wall
                and item.demand.purpose is OpeningPurpose.CASED_OPENING
                and {context.prepared.rooms_by_id[r].room_type for r in item.wall.room_ids}
                == {RoomType.LIVING_ROOM, RoomType.HALLWAY}
            ):
                hallway_wall_connections[item.wall.id].append(item.selected)
            if len(item.wall.room_ids) == 2:
                rooms = context.prepared.rooms_by_id
                left, right = item.wall.room_ids
                for room_id, other_id in ((left, right), (right, left)):
                    if rooms[other_id].room_type is not RoomType.HALLWAY:
                        continue
                    room_type = rooms[room_id].room_type
                    if (context.config.policy.prefer_hallway_access and room_type in
                            (RoomType.BEDROOM, RoomType.KITCHEN, RoomType.BATHROOM)):
                        hallway_access[room_id].append(item.selected)
                    if (context.config.policy.prefer_dining_hallway_cased_opening_per_wall
                            and room_type is RoomType.DINING_ROOM
                            and item.demand.purpose is OpeningPurpose.CASED_OPENING):
                        key = (room_id, physical_wall_key(context.prepared, item.wall, room_id))
                        dining_hallway_walls[key].append(item.selected)
        option_cost = item.option_cost * scale + 1
        costs.append(item.position_cost + option_cost * item.selected
                     + 4 * item.clearance_deficit + 2 * item.window_clearance_deficit)
        preference_bound += item.wall.length + option_cost + 8 * round(preferred * scale)
    normal_preference_bound = preference_bound
    strong_clearance_weight = normal_preference_bound + 1
    desired_clearance_bound = sum(
        2 * round(policy.desired_minimum_clearance * context.prepared.scale)
        for item in context.all_variables
        if (policy := context.config.door_policy(
            tuple(context.prepared.rooms_by_id[r].room_type for r in item.wall.room_ids),
            item.demand.purpose,
            shared=item.wall.kind is WallKind.SHARED,
        )) is not None and policy.desired_minimum_clearance is not None
    )
    preference_bound += desired_clearance_bound * strong_clearance_weight
    for item in context.all_variables:
        costs.append(item.desired_clearance_deficit * strong_clearance_weight)
    passage_weight = preference_bound + 1
    secondary_weight = passage_weight * (len(passage_terms) + 1)
    extra_weight = secondary_weight * (len(secondary_terms) + 1)
    first_windows: list[Any] = []
    extra_windows: list[Any] = []
    for demand in context.demands:
        if demand.opening_type is not OpeningType.WINDOW:
            continue
        selected = sum(item.selected for item in context.variables_by_demand.get(demand.id, ()))
        (first_windows if demand.objective_tier == "window" else extra_windows).append(selected)
    first_weight = extra_weight * (len(extra_windows) + 1)
    direct_connection_weight = first_weight * (len(first_windows) + 1)
    direct_connection_count = len(dining_connections) + len(hallway_wall_connections) + len(dining_hallway_walls)
    hallway_access_weight = direct_connection_weight * (direct_connection_count + 1)
    if hallway_access_weight * (len(hallway_access) + 1) >= (1 << 60):
        raise OpeningConfigurationError("opening coverage objective exceeds safe integer limits")

    # Reward a direct living-room passage once per dining room, not once per
    # candidate or living room. This dominates the ordinary passage penalty,
    # without changing the set of feasible opening layouts.
    direct_dining = []
    for room_id, selections in sorted(dining_connections.items()):
        connected = context.model.NewBoolVar(context.new_name("living_dining_passage", room_id))
        context.model.AddMaxEquality(connected, selections)
        direct_dining.append(connected)
    # The extra hallway passage is useful even when the same room pair is
    # connected elsewhere. Reward each eligible wall once, not every width option.
    direct_hallway_walls = []
    for wall_id, selections in sorted(hallway_wall_connections.items()):
        connected = context.model.NewBoolVar(context.new_name("living_hallway_wall_passage", wall_id))
        context.model.AddMaxEquality(connected, selections)
        context.model.Add(sum(selections) <= 1)
        direct_hallway_walls.append(connected)
    dining_wall_terms = []
    for key, selections in sorted(dining_hallway_walls.items(), key=lambda entry: str(entry[0])):
        connected = context.model.NewBoolVar(context.new_name("dining_hallway_wall_passage", str(key)))
        context.model.AddMaxEquality(connected, selections)
        dining_wall_terms.append(connected)
    hallway_access_terms = []
    for room_id, selections in sorted(hallway_access.items()):
        connected = context.model.NewBoolVar(context.new_name("preferred_hallway_access", room_id))
        context.model.AddMaxEquality(connected, selections)
        hallway_access_terms.append(connected)
    # Normal passage quality matters after avoiding extra passages. Window count
    # rewards stop at the configured target, never simply fill the available walls.
    objective = (
        hallway_access_weight * sum(hallway_access_terms)
        + direct_connection_weight * (sum(direct_dining) + sum(direct_hallway_walls) + sum(dining_wall_terms))
        + first_weight * sum(first_windows) + extra_weight * sum(extra_windows)
        + secondary_weight * sum(secondary_terms) - passage_weight * sum(passage_terms)
        - sum(costs)
    )
    context.model.Maximize(objective)
    if hallway_access_terms:
        context.objective_terms.append("preferred_hallway_access")
    if dining_wall_terms:
        context.objective_terms.append("dining_hallway_cased_opening_per_wall")
    if direct_dining:
        context.objective_terms.append("living_dining_cased_opening")
    if direct_hallway_walls:
        context.objective_terms.append("living_hallway_cased_opening_per_wall")
    context.objective_terms.extend(("window_coverage", "preferred_window_count",
                                    "secondary_entrance", "passage_economy", "placement_quality"))
    return True, objective


def _apply_objective(context: OpeningModelContext) -> tuple[bool, Any]:
    if context.config.objective.strategy == "coverage" and context.all_variables:
        return _coverage_objective(context)
    if not context.all_variables:
        return False, 0
    maximum_position = sum(item.wall.length for item in context.all_variables)
    option_stride = maximum_position + len(context.all_variables) + 1
    maximum_preference = sum(
        item.wall.length + 1 + item.option_cost * option_stride
        for item in context.all_variables
    )
    clearance_stride = maximum_preference + 1
    maximum_window_deficit = sum(
        2
        * round(
            context.config.window_policy(
                context.prepared.rooms_by_id[item.demand.room_ids[0]].room_type
            ).preferred_clearance
            * context.prepared.scale
        )
        for item in context.all_variables
        if item.demand.opening_type is OpeningType.WINDOW
    )
    maximum_preference += maximum_window_deficit * clearance_stride

    demand_selection = {
        demand.id: sum(
            item.selected for item in context.variables_by_demand.get(demand.id, ())
        )
        for demand in context.demands
    }
    coefficient_by_tier: dict[str, int] = {}
    lower_maximum = maximum_preference
    for tier in context.config.objective.tier_order:
        coefficient_by_tier[tier] = lower_maximum + 1
        tier_count = sum(
            1 for demand in context.demands if demand.objective_tier == tier
        )
        lower_maximum += coefficient_by_tier[tier] * tier_count

    unknown = {
        demand.objective_tier
        for demand in context.demands
        if demand.objective_tier not in coefficient_by_tier
    }
    if unknown:
        raise OpeningConfigurationError(
            f"objective tiers are not configured: {', '.join(sorted(unknown))}"
        )

    objective_bound = sum(
        item.wall.length
        + 1
        + item.option_cost * option_stride
        + coefficient_by_tier[item.demand.objective_tier]
        for item in context.all_variables
    )
    objective_bound += maximum_window_deficit * clearance_stride
    if objective_bound >= (1 << 62):
        raise OpeningConfigurationError("opening objective exceeds safe integer limits")
    preference_costs = [
        item.position_cost
        + (item.option_cost * option_stride + 1) * item.selected
        + item.window_clearance_deficit * clearance_stride
        for item in context.all_variables
    ]
    rewards = []
    for demand in context.demands:
        selection = demand_selection[demand.id]
        if demand.options and not (
            demand.feature_id == "interior_doors"
            and demand.category == "other_interior"
        ):
            rewards.append(coefficient_by_tier[demand.objective_tier] * selection)
            context.objective_terms.append(
                f"select:{demand.id}:{demand.objective_tier}"
            )
    secondary = sum(rewards) - sum(preference_costs)
    clearance_terms = _legacy_clearance_terms(context)
    context.model.Minimize(sum(clearance_terms))
    context.objective_terms.append("interior_clearance_deficit")
    context.objective_terms.append("wall_preference_and_opening_positioning")
    return True, secondary


def _legacy_clearance_terms(context: OpeningModelContext) -> tuple[Any, ...]:
    ordinary_bound = sum(
        2 * round(
            policy.preferred_clearance * context.prepared.scale
        )
        for item in context.all_variables
        if (policy := context.config.door_policy(
            tuple(context.prepared.rooms_by_id[r].room_type for r in item.wall.room_ids),
            item.demand.purpose,
            shared=item.wall.kind is WallKind.SHARED,
        )) is not None
    )
    strong_clearance_weight = ordinary_bound + 1
    desired_bound = sum(
        2 * round(policy.desired_minimum_clearance * context.prepared.scale)
        for item in context.all_variables
        if (policy := context.config.door_policy(
            tuple(context.prepared.rooms_by_id[r].room_type for r in item.wall.room_ids),
            item.demand.purpose,
            shared=item.wall.kind is WallKind.SHARED,
        )) is not None and policy.desired_minimum_clearance is not None
    )
    if ordinary_bound + desired_bound * strong_clearance_weight >= (1 << 62):
        raise OpeningConfigurationError("opening clearance objective exceeds safe integer limits")
    return tuple(
        item.desired_clearance_deficit * strong_clearance_weight + item.clearance_deficit
        for item in context.all_variables
    )


def build_opening_model(
    prepared: PreparedFloorPlan,
    config: FloorPlanOpeningsConfig,
    registry: OpeningFeatureRegistry,
) -> BuiltOpeningModel:
    demands = _build_demands(prepared, config, registry)
    context = OpeningModelContext(
        model=cp_model.CpModel(),
        prepared=prepared,
        config=config,
        demands=demands,
    )
    _create_variables(context)
    _apply_constraints(context)
    has_objective, secondary = _apply_objective(context)
    return BuiltOpeningModel(
        context=context,
        has_objective=has_objective,
        secondary_objective=secondary,
        clearance_deficits=_legacy_clearance_terms(context),
    )
