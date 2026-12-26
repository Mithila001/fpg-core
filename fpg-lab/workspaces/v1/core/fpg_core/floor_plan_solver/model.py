from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ortools.sat.python import cp_model

from ..domain import RoomType, RoomWidthAxis
from .config import FloorPlanSolverConfig
from .exceptions import InvalidSpecificationError
from .preparation import PreparedProblem, PreparedRoom


@dataclass(slots=True)
class RoomVariables:
    room: PreparedRoom
    present: Any
    x: Any
    y: Any
    width: Any
    length: Any
    x_end: Any
    y_end: Any
    area: Any
    x_interval: Any
    y_interval: Any


@dataclass(slots=True)
class ModelContext:
    model: Any
    problem: PreparedProblem
    config: FloorPlanSolverConfig
    room_variables: dict[str, RoomVariables]
    adjacency_cache: dict[tuple[str, str, int], Any] = field(default_factory=dict)
    exposure_cache: dict[tuple[str, str, int | None], Any] = field(default_factory=dict)
    exposure_blocker_cache: dict[tuple[str, str, str], Any] = field(
        default_factory=dict
    )
    _name_counter: int = 0
    _diagnostic_assumption: Any = None

    def require(self, constraint: Any) -> Any:
        """Guard a policy requirement only during assumption analysis.

        Keep geometry definitions and shared reification unconditional.
        """
        if self._diagnostic_assumption is not None:
            constraint.OnlyEnforceIf(self._diagnostic_assumption)
        return constraint

    def variables_for(self, room_id_key: str) -> RoomVariables:
        return self.room_variables[room_id_key]

    def new_name(self, prefix: str, *parts: object) -> str:
        self._name_counter += 1
        suffix = "_".join(str(part) for part in parts if str(part))
        if suffix:
            return f"{prefix}_{suffix}_{self._name_counter}"
        return f"{prefix}_{self._name_counter}"


@dataclass(frozen=True, slots=True)
class BuiltModel:
    context: ModelContext
    has_objective: bool
    applied_hard_constraints: tuple[str, ...]
    applied_soft_constraints: tuple[str, ...]
    penalty_terms: tuple[str, ...]


def _create_room_variables(
    model: Any,
    problem: PreparedProblem,
    room: PreparedRoom,
    optional: bool = False,
    coordinate_step: int = 1,
) -> RoomVariables:
    prefix = room.variable_name
    floor = problem.floor

    present = model.NewBoolVar(f"{prefix}_present")
    if not optional:
        model.Add(present == 1)
    x = model.NewIntVar(0, floor.width, f"{prefix}_x")
    y = model.NewIntVar(0, floor.length, f"{prefix}_y")
    width = model.NewIntVar(0, room.max_width, f"{prefix}_width")
    length = model.NewIntVar(0, room.max_length, f"{prefix}_length")
    if coordinate_step > 1:
        for variable, maximum, name in (
            (x, floor.width, "x"), (y, floor.length, "y"),
            (width, room.max_width, "width"), (length, room.max_length, "length"),
        ):
            grid = model.NewIntVar(0, maximum // coordinate_step, f"{prefix}_{name}_grid")
            model.Add(variable == coordinate_step * grid)
    x_end = model.NewIntVar(0, floor.width, f"{prefix}_x_end")
    y_end = model.NewIntVar(0, floor.length, f"{prefix}_y_end")
    area = model.NewIntVar(0, room.max_area, f"{prefix}_area")

    model.Add(x_end == x + width)
    model.Add(y_end == y + length)
    model.AddMultiplicationEquality(area, [width, length])

    model.Add(width >= room.min_width).OnlyEnforceIf(present)
    model.Add(length >= room.min_length).OnlyEnforceIf(present)
    model.Add(area >= room.min_area).OnlyEnforceIf(present)
    model.Add(area <= room.max_area)
    if optional:
        # Missing candidates have no occupied geometry, area or wall length.
        for value in (x, y, width, length):
            model.Add(value == 0).OnlyEnforceIf(present.Not())

    if room.width_axis is RoomWidthAxis.X:
        # The reference min_width/max_width range applies to the X span.
        model.Add(width <= room.max_short_side)

    elif room.width_axis is RoomWidthAxis.Y:
        # The reference min_width/max_width range applies to the Y span.
        model.Add(length <= room.max_short_side)

    else:
        # Existing behavior: either axis may be the constrained width side.
        width_is_short = model.NewBoolVar(f"{prefix}_width_is_short")
        length_is_short = model.NewBoolVar(f"{prefix}_length_is_short")

        model.Add(width <= room.max_short_side).OnlyEnforceIf(width_is_short)

        model.Add(length <= room.max_short_side).OnlyEnforceIf(length_is_short)

        model.AddBoolOr([width_is_short, length_is_short])

    if optional:
        x_interval = model.NewOptionalIntervalVar(x, width, x_end, present, f"{prefix}_x_interval")
        y_interval = model.NewOptionalIntervalVar(y, length, y_end, present, f"{prefix}_y_interval")
    else:
        x_interval = model.NewIntervalVar(x, width, x_end, f"{prefix}_x_interval")
        y_interval = model.NewIntervalVar(y, length, y_end, f"{prefix}_y_interval")

    return RoomVariables(
        room=room,
        present=present,
        x=x,
        y=y,
        width=width,
        length=length,
        x_end=x_end,
        y_end=y_end,
        area=area,
        x_interval=x_interval,
        y_interval=y_interval,
    )


def create_model_context(
    problem: PreparedProblem,
    config: FloorPlanSolverConfig,
) -> ModelContext:
    """Create variables and mandatory model invariants.

    Containment, room size/area ranges, required-room presence, and non-overlap
    are structural invariants. Configurations cannot disable them.
    """

    model: Any = cp_model.CpModel()
    bounds = config.hallway_count_range
    room_variables = {
        room.id_key: _create_room_variables(
            model, problem, room, bounds is not None and room.room_type is RoomType.HALLWAY,
            config.preparation.coordinate_step,
        )
        for room in problem.rooms
    }
    if bounds is not None:
        hallways = [r.present for r in room_variables.values() if r.room.room_type is RoomType.HALLWAY]
        minimum, maximum = bounds
        if maximum > len(hallways):
            raise InvalidSpecificationError("Hallway selection range exceeds the supplied candidate count")
        model.Add(sum(hallways) >= minimum)
        model.Add(sum(hallways) <= maximum)

    model.AddNoOverlap2D(
        [variables.x_interval for variables in room_variables.values()],
        [variables.y_interval for variables in room_variables.values()],
    )

    return ModelContext(
        model=model,
        problem=problem,
        config=config,
        room_variables=room_variables,
    )


def _bounded_constraint(
    model: Any,
    variable: Any,
    lower: int,
    upper: int,
    present: Any,
) -> None:
    model.Add(variable >= min(lower, upper)).OnlyEnforceIf(present)
    model.Add(variable <= max(lower, upper)).OnlyEnforceIf(present)


def apply_seed_policy(context: ModelContext) -> None:
    seed = context.problem.seed
    policy = context.config.seed
    if seed is None:
        return

    scale = context.problem.scale
    floor = context.problem.floor
    position_delta = (
        scale.minimum_length(policy.position_tolerance)
        if policy.position_tolerance is not None
        else None
    )
    size_delta = (
        scale.minimum_length(policy.size_tolerance)
        if policy.size_tolerance is not None
        else None
    )

    step = context.config.preparation.coordinate_step

    def hint(value: int, maximum: int) -> int:
        return value if step == 1 else max(0, min(maximum, value)) // step * step

    for room_id_key, room_seed in seed.rooms.items():
        variables = context.room_variables.get(room_id_key)
        if variables is None:
            continue
        room = variables.room

        if policy.apply_hints:
            context.model.AddHint(variables.x, hint(room_seed.x, floor.width))
            context.model.AddHint(variables.y, hint(room_seed.y, floor.length))
            if room_seed.width is not None:
                context.model.AddHint(variables.width, hint(room_seed.width, room.max_width))
            if room_seed.length is not None:
                context.model.AddHint(variables.length, hint(room_seed.length, room.max_length))

        if position_delta is not None:
            if room_seed.center_x is not None and room_seed.center_y is not None:
                context.model.Add(
                    2 * variables.x + variables.width
                    >= 2 * (room_seed.center_x - position_delta)
                ).OnlyEnforceIf(variables.present)
                context.model.Add(
                    2 * variables.x + variables.width
                    <= 2 * (room_seed.center_x + position_delta)
                ).OnlyEnforceIf(variables.present)
                context.model.Add(
                    2 * variables.y + variables.length
                    >= 2 * (room_seed.center_y - position_delta)
                ).OnlyEnforceIf(variables.present)
                context.model.Add(
                    2 * variables.y + variables.length
                    <= 2 * (room_seed.center_y + position_delta)
                ).OnlyEnforceIf(variables.present)
            else:
                _bounded_constraint(
                    context.model,
                    variables.x,
                    max(0, room_seed.x - position_delta),
                    min(floor.width - room.min_width, room_seed.x + position_delta),
                    variables.present,
                )
                _bounded_constraint(
                    context.model,
                    variables.y,
                    max(0, room_seed.y - position_delta),
                    min(floor.length - room.min_length, room_seed.y + position_delta),
                    variables.present,
                )

        if size_delta is not None and room_seed.width is not None:
            _bounded_constraint(
                context.model,
                variables.width,
                max(room.min_width, room_seed.width - size_delta),
                min(room.max_width, room_seed.width + size_delta),
                variables.present,
            )
        if size_delta is not None and room_seed.length is not None:
            _bounded_constraint(
                context.model,
                variables.length,
                max(room.min_length, room_seed.length - size_delta),
                min(room.max_length, room_seed.length + size_delta),
                variables.present,
            )
