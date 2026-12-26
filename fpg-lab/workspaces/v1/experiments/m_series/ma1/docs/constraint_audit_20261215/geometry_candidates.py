"""Isolated geometry formulation experiments; never imported by production.

``restore = install(mode)`` patches only this Python process. Call ``restore()``
after building a candidate model. No original source/configuration is changed.
Modes are intentionally independent so benchmarks can attribute their effects.
"""
from __future__ import annotations

from typing import Any


def _comparison_cache(context, left, right):
    """Exactly reify an integer affine comparison, sharing equal/complement rows."""
    from ortools.sat.python import cp_model_helper

    model = context.model
    cache = getattr(model, "_ma1_audit_comparison_cache", None)
    if cache is None:
        cache = model._ma1_audit_comparison_cache = {}
    flat = cp_model_helper.FlatIntExpr(left - right)
    terms = tuple(sorted((v.Index(), int(c)) for v, c in zip(flat.vars, flat.coeffs) if c))
    offset = int(flat.offset)
    if not terms:
        return model.NewConstant(int(offset <= 0))
    key = (terms, offset)
    if key in cache:
        return cache[key]
    literal = model.NewBoolVar(context.new_name("audit_shared_le"))
    model.Add(left <= right).OnlyEnforceIf(literal)
    model.Add(left >= right + 1).OnlyEnforceIf(literal.Not())
    cache[key] = literal
    # For integral expressions, NOT(e <= 0) is exactly -e + 1 <= 0.
    cache[(tuple((i, -c) for i, c in terms), 1 - offset)] = literal.Not()
    return literal


def _positive_segment(context, room, side: str, minimum: int | None, enabled):
    """If enabled, require one unobstructed segment (existential witness).

    This helper deliberately does not return an exact truth predicate. It is
    used solely by positive HARD requirements. Negative predicates and every
    soft score retain the original exact exposure implementation.
    """
    from fpg_core.floor_plan_solver.constraints.exposure import _le

    model = context.model
    horizontal = side in ("front", "back")
    if side not in ("front", "back", "left", "right"):
        raise ValueError(f"Unknown exposure side: {side}")
    start, end = (room.x, room.x_end) if horizontal else (room.y, room.y_end)
    limit = context.problem.floor.width if horizontal else context.problem.floor.length
    if minimum is None:
        segment_start, segment_end = start, end
    else:
        segment_start = model.NewIntVar(0, limit, context.new_name("audit_exposure_start"))
        segment_end = segment_start + minimum
        model.Add(segment_start >= start).OnlyEnforceIf(enabled)
        model.Add(segment_end <= end).OnlyEnforceIf(enabled)
    model.AddImplication(enabled, room.present)
    for other in context.room_variables.values():
        if other is room:
            continue
        a, b = (other.x, other.x_end) if horizontal else (other.y, other.y_end)
        before, after = {
            "front": (other.y_end, room.y),
            "back": (room.y_end, other.y),
            "left": (other.x_end, room.x),
            "right": (room.x_end, other.x),
        }[side]
        outward = _le(context, before, after)
        choose_before = model.NewBoolVar(context.new_name("audit_exposure_blocker_side"))
        guard = [enabled, other.present, outward]
        model.Add(segment_end <= a).OnlyEnforceIf(guard + [choose_before])
        model.Add(segment_start >= b).OnlyEnforceIf(guard + [choose_before.Not()])


def _hard_rules(context, settings, key, *, all_positive: bool):
    from fpg_core.floor_plan_solver.constraints.exposure import _le, exposure_literal
    from fpg_core.floor_plan_solver.exceptions import InvalidProfileError

    model = context.model

    def validate_span(node, ident):
        if "all" in node or "any" in node:
            for child in node.get("all", node.get("any", ())):
                validate_span(child, ident)
        elif node["coverage"] == "minimum_continuous_length":
            span = context.problem.floor.width if node["side"] in ("front", "back") else context.problem.floor.length
            if context.problem.scale.minimum_length(node["minimum_length"]) > span:
                raise InvalidProfileError(f"{key}.{ident}: minimum_length exceeds floor span")

    def require_node(node, room, enabled):
        if "all" in node:
            for child in node["all"]:
                require_node(child, room, enabled)
            return
        if "any" in node:
            choices = []
            for child in node["any"]:
                choice = model.NewBoolVar(context.new_name("audit_exposure_choice"))
                model.AddImplication(choice, enabled)
                require_node(child, room, choice)
                choices.append(choice)
            model.AddBoolOr(choices).OnlyEnforceIf(enabled)
            return
        coverage, side = node["coverage"], node["side"]
        if coverage in ("not_full_wall", "no_exposure"):
            exact = exposure_literal(context, room, side, None if coverage == "not_full_wall" else 1)
            model.Add(exact == 0).OnlyEnforceIf(enabled)
        elif coverage == "full_wall":
            if all_positive:
                _positive_segment(context, room, side, None, enabled)
            else:
                model.Add(exposure_literal(context, room, side) == 1).OnlyEnforceIf(enabled)
        elif coverage == "minimum_or_full_wall":
            minimum = context.problem.scale.minimum_length(node["minimum_length"])
            span = context.problem.floor.width if side in ("front", "back") else context.problem.floor.length
            if minimum >= span:
                require_node({"side": side, "coverage": "full_wall"}, room, enabled)
            else:
                length = room.width if side in ("front", "back") else room.length
                short = _le(context, length, minimum)
                full_choice = model.NewBoolVar(context.new_name("audit_exposure_short"))
                segment_choice = model.NewBoolVar(context.new_name("audit_exposure_long"))
                # A choice selects the same size branch as the original exact formula.
                model.AddImplication(full_choice, enabled)
                model.AddImplication(full_choice, short)
                model.AddImplication(segment_choice, enabled)
                model.AddImplication(segment_choice, short.Not())
                model.AddBoolOr([full_choice, segment_choice]).OnlyEnforceIf(enabled)
                require_node({"side": side, "coverage": "full_wall"}, room, full_choice)
                _positive_segment(context, room, side, minimum, segment_choice)
        else:
            minimum = 1 if coverage == "any_segment" else context.problem.scale.minimum_length(node["minimum_length"])
            _positive_segment(context, room, side, minimum, enabled)

    for rule in settings["rules"]:
        validate_span(rule["requirement"], rule["id"])
        rooms = [r for r in context.room_variables.values() if r.room.room_type in rule["room_types"]]
        policy = rule["match"]["policy"]
        if not rooms:
            if policy != "all":
                context.require(model.AddBoolOr([]))
            continue
        choices = []
        for room in rooms:
            enabled = model.NewBoolVar(context.new_name("audit_exposure_requirement"))
            model.AddImplication(enabled, room.present)
            require_node(rule["requirement"], room, enabled)
            if policy == "all":
                context.require(model.Add(enabled == 1)).OnlyEnforceIf(room.present)
            choices.append(enabled)
        if policy != "all":
            context.require(model.Add(sum(choices) >= rule["match"]["count"]))
    return []


def _projection_factory(*, compact: bool, cached: bool):
    def projection(context, start_a, end_a, start_b, end_b, limit):
        model = context.model
        key = (tuple(sorted(((start_a.Index(), end_a.Index()), (start_b.Index(), end_b.Index())))), limit)
        store = getattr(model, "_ma1_audit_projection_cache", None)
        if store is None:
            store = model._ma1_audit_projection_cache = {}
        if cached and key in store:
            return store[key]
        if compact:
            # min(a,b)-max(c,d) == min(a-c,a-d,b-c,b-d).
            span = model.NewIntVar(-limit, limit, context.new_name("audit_projection_span"))
            model.AddMinEquality(span, [end_a-start_a, end_a-start_b, end_b-start_a, end_b-start_b])
        else:
            start = model.NewIntVar(0, limit, context.new_name("audit_projection_start"))
            end = model.NewIntVar(0, limit, context.new_name("audit_projection_end"))
            span = model.NewIntVar(-limit, limit, context.new_name("audit_projection_span"))
            model.AddMaxEquality(start, [start_a, start_b])
            model.AddMinEquality(end, [end_a, end_b])
            model.Add(span == end-start)
        value = model.NewIntVar(0, limit, context.new_name("audit_projection"))
        model.AddMaxEquality(value, [0, span])
        if cached:
            store[key] = value
        return value
    return projection


def install(mode: str = "comparison_cache"):
    """Install one research mode and return a no-argument restore function."""
    from fpg_core.floor_plan_solver.constraints import exposure, exposure_rules
    from fpg_core.floor_plan_solver.constraints.room_specific import h_front_facing

    changes = []

    def patch(module, name, replacement):
        changes.append((module, name, getattr(module, name)))
        setattr(module, name, replacement)

    if mode == "comparison_cache":
        patch(exposure, "_le", _comparison_cache)
        patch(exposure_rules, "_le", _comparison_cache)
    elif mode in ("exposure_witness", "exposure_witness_all"):
        original = exposure_rules.apply_rules

        def apply(context, settings, key, *, soft=False):
            if soft:
                return original(context, settings, key, soft=True)
            return _hard_rules(context, settings, key, all_positive=mode == "exposure_witness_all")

        patch(exposure_rules, "apply_rules", apply)
        patch(h_front_facing, "apply_rules", apply)
    elif mode in ("projection_cache", "projection_compact", "projection_compact_cached"):
        from fpg_core.floor_plan_solver.constraints import h_fully_shared_wall as shared
        from fpg_core.floor_plan_solver.constraints.room_specific import (
            h_hallway_shared_wall as hall,
            h_hallway_parallel_overlap as parallel,
            h_bathroom_hallway_shared_wall as bathroom,
            s_hallway_efficiency as efficiency,
        )
        cached = mode != "projection_compact"
        projected = _projection_factory(compact=mode != "projection_cache", cached=cached)

        def interval(context, first_start, first_end, second_start, second_end, axis_limit, name, first, second):
            return projected(context, first_start, first_end, second_start, second_end, axis_limit)

        original_touching = shared._touching_overlap

        def touching(context, face_a, face_b, projection, limit):
            if not cached:
                return original_touching(context, face_a, face_b, projection, limit)
            model = context.model
            store = getattr(model, "_ma1_audit_contact_cache", None)
            if store is None:
                store = model._ma1_audit_contact_cache = {}
            key = (tuple(sorted((face_a.Index(), face_b.Index()))), projection.Index(), limit)
            if key not in store:
                store[key] = original_touching(context, face_a, face_b, projection, limit)
            return store[key]

        def bathroom_overlaps(context, first, second):
            result = {}
            directions = (
                ("right", first.x_end, second.x, first.y, first.y_end, second.y, second.y_end),
                ("left", first.x, second.x_end, first.y, first.y_end, second.y, second.y_end),
                ("back", first.y_end, second.y, first.x, first.x_end, second.x, second.x_end),
                ("front", first.y, second.y_end, first.x, first.x_end, second.x, second.x_end),
            )
            for side, face_a, face_b, start_a, end_a, start_b, end_b in directions:
                limit = context.problem.floor.length if side in ("right", "left") else context.problem.floor.width
                overlap = projected(context, start_a, end_a, start_b, end_b, limit)
                result[side] = touching(context, face_a, face_b, overlap, limit)
            return result

        patch(shared, "_projected_overlap", projected)
        patch(shared, "_touching_overlap", touching)
        patch(hall, "_interval_overlap", interval)
        patch(parallel, "_interval_overlap", interval)
        patch(efficiency, "_interval_overlap", interval)
        patch(bathroom, "_shared_side_overlaps", bathroom_overlaps)
    elif mode == "cumulative_redundancy":
        from fpg_core.floor_plan_solver import model as model_module, builder
        original_context = model_module.create_model_context

        def with_capacity(problem, config):
            context = original_context(problem, config)
            rooms = tuple(context.room_variables.values())
            context.model.AddCumulative(
                [r.x_interval for r in rooms], [r.length for r in rooms], problem.floor.length
            )
            context.model.AddCumulative(
                [r.y_interval for r in rooms], [r.width for r in rooms], problem.floor.width
            )
            return context

        patch(model_module, "create_model_context", with_capacity)
        patch(builder, "create_model_context", with_capacity)
    else:
        raise ValueError(f"Unknown geometry candidate: {mode}")

    def restore():
        for module, name, original in reversed(changes):
            setattr(module, name, original)

    return restore
