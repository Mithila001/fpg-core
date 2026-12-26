"""Isolated equivalent hard-model candidates; research-only installation hooks.

No original module is written. install(mode) returns a restoration callable;
restore() restores all currently installed hooks. Use one mode per process for
measurement. Production adoption would place each implementation beside its
original helper, never import this audit module or its patching mechanism.
"""
from __future__ import annotations

from functools import lru_cache
from math import gcd, isqrt

_PATCHES = []


def _patch(module, name, replacement):
    previous = getattr(module, name)
    _PATCHES.append((module, name, previous))
    setattr(module, name, replacement)


def restore():
    while _PATCHES:
        module, name, previous = _PATCHES.pop()
        setattr(module, name, previous)


@lru_cache(maxsize=16)
def disk_facets(radius: int):
    """Exact integer disk hull: return facets a*x+b*y <= c.

    For each integer x, the points (x,+/-isqrt(R²-x²)) bound every
    feasible integer y. The convex hull contains every disk lattice point;
    it lies inside the (convex) Euclidean disk. Consequently its integer
    points are EXACTLY those satisfying x²+y² <= R², without rounding loss.
    """
    if radius < 1:
        return ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0))
    points = sorted(set(
        (x, sign * isqrt(radius * radius - x * x))
        for x in range(-radius, radius + 1)
        for sign in (-1, 1)
    ))
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower = []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    facets = []
    for p, q in zip(hull, hull[1:] + hull[:1]):
        a, b = q[1] - p[1], p[0] - q[0]
        c = a * p[0] + b * p[1]
        common = gcd(gcd(abs(a), abs(b)), abs(c))
        facets.append((a // common, b // common, c // common))
    return tuple(facets)


def near_via_hall_hull(context, kitchen, dining, hall, overlap):
    """Original route witness and endpoint restrictions; exact linear disk."""
    from fpg_lab.experiments.m_series.ma1 import constraints as ma1
    model, floor = context.model, context.problem.floor
    radius = context.problem.scale.maximum_length(ma1.KITCHEN_DINING_TRAVEL_LIMIT)
    # Very large arbitrary coordinate scales should not cause unbounded model
    # construction. The unchanged quadratic helper remains the safe fallback.
    if radius > 10000:
        return _ORIGINAL_ROUTE(context, kitchen, dining, hall, overlap)
    via = ma1._all(context,
        ma1.adjacency_literal(context, kitchen, hall, overlap),
        ma1.adjacency_literal(context, dining, hall, overlap))
    points = []
    for room in (kitchen, dining):
        x = model.NewIntVar(0, floor.width, context.new_name("ma1_connection_x"))
        y = model.NewIntVar(0, floor.length, context.new_name("ma1_connection_y"))
        for item in (room, hall):
            model.Add(x >= item.x).OnlyEnforceIf(via)
            model.Add(x <= item.x_end).OnlyEnforceIf(via)
            model.Add(y >= item.y).OnlyEnforceIf(via)
            model.Add(y <= item.y_end).OnlyEnforceIf(via)
        points.append((x, y))
    dx = points[0][0] - points[1][0]
    dy = points[0][1] - points[1][1]
    for a, b, c in disk_facets(radius):
        model.Add(a * dx + b * dy <= c).OnlyEnforceIf(via)
    return via


def exact_shared_wall_compact(context, first, second, minimum_overlap):
    """Same fully reified contact, with direct equality and shared axis tests."""
    from fpg_core.floor_plan_solver.constraints.room_specific import h_attached_bathroom_pairing as pairing
    model = context.model
    def equal(left, right):
        lit = model.NewBoolVar(context.new_name("pair_edge_equal"))
        model.Add(left == right).OnlyEnforceIf(lit)
        model.Add(left != right).OnlyEnforceIf(lit.Not())
        return lit
    def le(left, right):
        return pairing._exact_less_equal_literal(context, left, right, "pair_projection")
    vertical = (le(first.y + minimum_overlap, second.y_end),
                le(second.y + minimum_overlap, first.y_end))
    horizontal = (le(first.x + minimum_overlap, second.x_end),
                  le(second.x + minimum_overlap, first.x_end))
    sides = [pairing._exact_and_literal(context, (equal(a, b), *tests), "pair_side")
             for a, b, tests in (
                 (first.x_end, second.x, vertical),
                 (first.x, second.x_end, vertical),
                 (first.y_end, second.y, horizontal),
                 (first.y, second.y_end, horizontal),
             )]
    adjacent = model.NewBoolVar(context.new_name("attached_bathroom_pair"))
    model.AddImplication(adjacent, first.present)
    model.AddImplication(adjacent, second.present)
    model.AddBoolOr(sides).OnlyEnforceIf(adjacent)
    for side in sides:
        model.AddImplication(side, adjacent)
    return adjacent


def parallel_overlap_compact(self, context, settings):
    """Reuse each hallway's geometric orientation; omit duplicate caps/ANDs."""
    from fpg_core.domain import RoomType
    from fpg_core.floor_plan_solver.constraints.base import require_room_types
    from fpg_core.floor_plan_solver.constraints.room_specific.h_hallway_shared_wall import _interval_overlap
    types = set(require_room_types(settings.get("hallway_room_types", (RoomType.HALLWAY,)),
                                  "hallway_parallel_overlap.hallway_room_types"))
    horizontal_cap = context.problem.scale.maximum_length(float(settings.get("horizontal_max_overlap", 40)))
    vertical_cap = context.problem.scale.maximum_length(float(settings.get("vertical_max_overlap", 30)))
    halls = [r for r in context.room_variables.values() if r.room.room_type in types]
    if len(halls) < 2:
        return
    orientations = {}
    for hall in halls:
        horizontal = context.model.NewBoolVar(context.new_name("geometric_horizontal", hall.room.id_key))
        context.model.Add(hall.width >= hall.length).OnlyEnforceIf(horizontal)
        context.model.Add(hall.width < hall.length).OnlyEnforceIf(horizontal.Not())
        orientations[hall.room.id_key] = horizontal
    for index, first in enumerate(halls):
        for second in halls[index + 1:]:
            fh, sh = orientations[first.room.id_key], orientations[second.room.id_key]
            ox = _interval_overlap(context, first.x, first.x_end, second.x, second.x_end,
                                   context.problem.floor.width, "parallel_x_overlap", first, second)
            oy = _interval_overlap(context, first.y, first.y_end, second.y, second.y_end,
                                   context.problem.floor.length, "parallel_y_overlap", first, second)
            context.require(context.model.Add(ox <= horizontal_cap)).OnlyEnforceIf([fh, sh])
            context.require(context.model.Add(oy <= vertical_cap)).OnlyEnforceIf([fh.Not(), sh.Not()])


def _span_cached_apply(original_apply, module):
    # The cache is local to one constraint invocation. No state persists across
    # models. This temporary dispatch hook is research scaffolding only.
    def apply(self, context, settings):
        original_span = module._room_span
        cache = {}
        def cached(ctx, hallway_types, horizontal):
            key = (tuple(hallway_types), bool(horizontal))
            if key not in cache:
                cache[key] = original_span(ctx, hallway_types, horizontal)
            return cache[key]
        module._room_span = cached
        try:
            return original_apply(self, context, settings)
        finally:
            module._room_span = original_span
    return apply


_ORIGINAL_ROUTE = None


def install(mode="route_hull"):
    """Install one independent candidate; return restore() for a finally block.

    modes: route_hull, pairing_compact, hard_cleanup, all_hard, area_table.
    These alter only constraint construction, never budgets, scoring, IDs,
    room count, geometric precision, diagnostics policy or seed policy.
    """
    global _ORIGINAL_ROUTE, _ORIGINAL_ROOM_VARIABLES
    restore()
    valid = {"route_hull", "pairing_compact", "hard_cleanup", "all_hard", "area_table"}
    if mode not in valid:
        raise ValueError(f"Unknown hard candidate: {mode}")
    if mode in {"route_hull", "all_hard"}:
        from fpg_lab.experiments.m_series.ma1 import constraints as ma1
        _ORIGINAL_ROUTE = ma1._near_via_hall
        _patch(ma1, "_near_via_hall", near_via_hall_hull)
    if mode in {"pairing_compact", "all_hard"}:
        from fpg_core.floor_plan_solver.constraints.room_specific import h_attached_bathroom_pairing as pairing
        _patch(pairing, "_exact_shared_wall_literal", exact_shared_wall_compact)
    if mode in {"hard_cleanup", "all_hard"}:
        from fpg_core.floor_plan_solver.constraints.room_specific import h_hallway_parallel_overlap as parallel
        from fpg_core.floor_plan_solver.constraints.room_specific import h_hallway_dimensions as dimensions
        _patch(parallel.HallwayParallelOverlapConstraint, "apply", parallel_overlap_compact)
        _patch(dimensions.HallwayDimensionsConstraint, "apply",
               _span_cached_apply(dimensions.HallwayDimensionsConstraint.apply, dimensions))
    if mode == "area_table":
        from fpg_core.floor_plan_solver import model as core_model
        _ORIGINAL_ROOM_VARIABLES = core_model._create_room_variables
        AREA_TABLE_STATS.clear()
        _patch(core_model, "_create_room_variables", create_room_variables_table)
    return restore


_ORIGINAL_ROOM_VARIABLES = None
AREA_TABLE_LIMIT = 5000
AREA_TABLE_STATS = []


@lru_cache(maxsize=128)
def area_tuples(min_width, max_width, min_length, max_length, min_area, max_area,
                max_short_side, axis, optional):
    """Exact structural tuples, or None when the bounded experiment is too large."""
    if min_width < 1 or min_length < 1 or max_length < 1:
        return None
    rows = [(0, 0, 0)] if optional else []
    lower_width = max(min_width, (min_area + max_length - 1) // max_length)
    upper_width = min(max_width, max_area // min_length)
    if axis == 'x':
        upper_width = min(upper_width, max_short_side)
    # Preserve capability at huge coordinate scales via the original product.
    if upper_width - lower_width + 1 > AREA_TABLE_LIMIT:
        return None
    for width in range(lower_width, upper_width + 1):
        lower_length = max(min_length, (min_area + width - 1) // width)
        upper_length = min(max_length, max_area // width)
        if axis == 'y' or (axis == 'any' and width > max_short_side):
            upper_length = min(upper_length, max_short_side)
        if len(rows) + max(0, upper_length-lower_length+1) > AREA_TABLE_LIMIT:
            return None
        rows.extend((width, length, width*length)
                    for length in range(lower_length, upper_length + 1))
    return tuple(rows)


def create_room_variables_table(model, problem, room, optional=False):
    """Replace only structural area multiplication by its finite exact relation.

    Policy rules (aspect ratio, dimensions, coverage, seed tolerances, etc.)
    remain outside the table. Their assumption guards are unchanged.
    """
    from fpg_core.domain import RoomWidthAxis
    from fpg_core.floor_plan_solver.model import RoomVariables
    axis = {RoomWidthAxis.X: 'x', RoomWidthAxis.Y: 'y', RoomWidthAxis.ANY: 'any'}[room.width_axis]
    tuples = area_tuples(room.min_width,room.max_width,room.min_length,room.max_length,
                        room.min_area,room.max_area,room.max_short_side,axis,optional)
    AREA_TABLE_STATS.append({'room':room.id_key,'used':tuples is not None,
                             'tuples':len(tuples) if tuples is not None else None})
    if tuples is None:
        return _ORIGINAL_ROOM_VARIABLES(model,problem,room,optional)
    prefix, floor = room.variable_name, problem.floor
    present = model.NewBoolVar(f'{prefix}_present')
    if not optional:
        model.Add(present == 1)
    x = model.NewIntVar(0,floor.width,f'{prefix}_x')
    y = model.NewIntVar(0,floor.length,f'{prefix}_y')
    width = model.NewIntVar(0,room.max_width,f'{prefix}_width')
    length = model.NewIntVar(0,room.max_length,f'{prefix}_length')
    x_end = model.NewIntVar(0,floor.width,f'{prefix}_x_end')
    y_end = model.NewIntVar(0,floor.length,f'{prefix}_y_end')
    area = model.NewIntVar(0,room.max_area,f'{prefix}_area')
    model.Add(x_end == x+width)
    model.Add(y_end == y+length)
    model.AddAllowedAssignments([width,length,area],tuples)
    model.Add(width >= room.min_width).OnlyEnforceIf(present)
    model.Add(length >= room.min_length).OnlyEnforceIf(present)
    model.Add(area >= room.min_area).OnlyEnforceIf(present)
    model.Add(area <= room.max_area)
    if optional:
        for value in (x,y,width,length):
            model.Add(value == 0).OnlyEnforceIf(present.Not())
    if room.width_axis is RoomWidthAxis.X:
        model.Add(width <= room.max_short_side)
    elif room.width_axis is RoomWidthAxis.Y:
        model.Add(length <= room.max_short_side)
    else:
        width_is_short=model.NewBoolVar(f'{prefix}_width_is_short')
        length_is_short=model.NewBoolVar(f'{prefix}_length_is_short')
        model.Add(width <= room.max_short_side).OnlyEnforceIf(width_is_short)
        model.Add(length <= room.max_short_side).OnlyEnforceIf(length_is_short)
        model.AddBoolOr([width_is_short,length_is_short])
    if optional:
        x_interval=model.NewOptionalIntervalVar(x,width,x_end,present,f'{prefix}_x_interval')
        y_interval=model.NewOptionalIntervalVar(y,length,y_end,present,f'{prefix}_y_interval')
    else:
        x_interval=model.NewIntervalVar(x,width,x_end,f'{prefix}_x_interval')
        y_interval=model.NewIntervalVar(y,length,y_end,f'{prefix}_y_interval')
    return RoomVariables(room=room,present=present,x=x,y=y,width=width,length=length,
                         x_end=x_end,y_end=y_end,area=area,
                         x_interval=x_interval,y_interval=y_interval)
