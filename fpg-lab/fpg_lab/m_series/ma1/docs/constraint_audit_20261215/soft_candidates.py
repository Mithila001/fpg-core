"""Isolated, reversible soft-objective formulation experiments.

No production file is modified. Call ``restore = install("shared_wall_grouped")``
before model construction, then ``restore()`` after that construction. Separate
variants keep one-hypothesis benchmark comparisons interpretable. These are
research replacements for private implementation functions, not public APIs.
"""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from itertools import combinations
import sys

from fpg_core.floor_plan_solver.constraints import base
from fpg_core.floor_plan_solver.constraints import h_fully_shared_wall as shared
from fpg_core.floor_plan_solver.constraints import s_floor_cluster_position as cluster


def grouped_shared_wall_penalty(self, context, settings):
    """Exact min-of-ratios reduction for groups with the same denominator.

    For d >= 1, min_i ceil(n_i/d) = ceil(min_i(n_i)/d). Wall-group
    denominators are integer combinations of one room's width and length.
    Every old group is retained; only identical-denominator groups are combined.
    """
    model = context.model
    limit = 2 * (context.problem.floor.width + context.problem.floor.length)
    penalties, active = [], []
    absent_cache = {}
    for room, contact, rule in shared._shared_wall_groups(context, settings):
        count = rule["minimum_shared_sides"]
        lengths = (room.width, room.length, room.width, room.length)
        allowance = min(
            Fraction(str(rule.get("uncovered_length_tolerance", 0)))
            * context.problem.scale.factor // 1,
            limit,
        )
        groups = [group for group in combinations(range(4), count)
                  if not (count == 2 and rule["arrangement"] == "adjacent"
                          and group[1] - group[0] == 2)]
        missing = {}
        for side in set(side for group in groups for side in group):
            cache_key = (room.room.id_key, side)
            absent = absent_cache.get(cache_key)
            if absent is None:
                absent = model.NewBoolVar(context.new_name("shared_wall_absent"))
                model.Add(contact[side] == 0).OnlyEnforceIf(absent)
                model.Add(contact[side] >= 1).OnlyEnforceIf(
                    [room.present, absent.Not()]
                )
                model.AddImplication(absent, room.present)
                absent_cache[cache_key] = absent
            missing[side] = absent
        by_denominator = defaultdict(list)
        for group in groups:
            width_count = sum(side % 2 == 0 for side in group)
            coefficients = (width_count, count - width_count)
            excess = model.NewIntVar(0, limit, context.new_name("shared_wall_excess"))
            model.AddMaxEquality(excess, [
                sum(lengths[side] - contact[side] for side in group) - allowance,
                sum(missing[side] for side in group),
                0,
            ])
            by_denominator[coefficients].append(excess)
        options = []
        for (width_count, length_count), excesses in by_denominator.items():
            total = model.NewIntVar(1, limit, context.new_name("shared_wall_total"))
            model.AddMaxEquality(total, [
                1, width_count * room.width + length_count * room.length,
            ])
            if len(excesses) == 1:
                smallest = excesses[0]
            else:
                smallest = model.NewIntVar(
                    0, limit, context.new_name("shared_wall_least_excess")
                )
                model.AddMinEquality(smallest, excesses)
            options.append(shared.ceil_ratio(
                context, base.PENALTY_MAX * smallest, total, base.PENALTY_MAX,
                denominator_max=limit,
            ))
        if len(options) == 1:
            best = options[0]
        else:
            best = model.NewIntVar(
                0, base.PENALTY_MAX, context.new_name("shared_wall_best")
            )
            model.AddMinEquality(best, options)
        penalties.append(best)
        active.append(room.present)
    if not penalties:
        return 0
    count = model.NewIntVar(1, len(active), context.new_name("shared_wall_active_count"))
    model.AddMaxEquality(count, [1, sum(active)])
    return shared.ceil_ratio(
        context, sum(penalties), count, base.PENALTY_MAX,
        denominator_max=len(active),
    )


def axis_best_shared_wall_penalty(self, context, settings):
    """Collapse interchangeable sides before evaluating each distinct ratio.

    For one chosen side of an axis, choosing the larger shared contact decreases
    both uncovered length and the zero-contact indicator. The allowed groups
    include every such choice for each retained (width-count, length-count).
    This therefore computes the exact old minimum, including nonzero tolerance.
    """
    model = context.model
    floor = context.problem.floor
    limit = 2 * (floor.width + floor.length)
    penalties, active = [], []
    side_absent_cache, best_contact_cache, best_absent_cache = {}, {}, {}
    for room, contact, rule in shared._shared_wall_groups(context, settings):
        count = rule["minimum_shared_sides"]
        allowance = min(
            Fraction(str(rule.get("uncovered_length_tolerance", 0)))
            * context.problem.scale.factor // 1,
            limit,
        )
        coefficients = set()
        for group in combinations(range(4), count):
            if count == 2 and rule["arrangement"] == "adjacent" and group[1] - group[0] == 2:
                continue
            widths = sum(side % 2 == 0 for side in group)
            coefficients.add((widths, count - widths))

        def absence(value, cache, key):
            result = cache.get(key)
            if result is None:
                result = model.NewBoolVar(context.new_name("shared_wall_absent"))
                model.Add(value == 0).OnlyEnforceIf(result)
                model.Add(value >= 1).OnlyEnforceIf([room.present, result.Not()])
                model.AddImplication(result, room.present)
                cache[key] = result
            return result

        def axis_components(axis, selected):
            if selected == 0:
                return 0, 0
            sides = (0, 2) if axis == 0 else (1, 3)
            if selected == 2:
                return (
                    sum(contact[side] for side in sides),
                    sum(absence(contact[side], side_absent_cache,
                                (room.room.id_key, side)) for side in sides),
                )
            key = (room.room.id_key, axis)
            best = best_contact_cache.get(key)
            if best is None:
                best = model.NewIntVar(
                    0, floor.width if axis == 0 else floor.length,
                    context.new_name("shared_wall_best_axis_contact"),
                )
                model.AddMaxEquality(best, [contact[side] for side in sides])
                best_contact_cache[key] = best
            return best, absence(best, best_absent_cache, key)

        options = []
        for width_count, length_count in sorted(coefficients):
            h_contact, h_absent = axis_components(0, width_count)
            v_contact, v_absent = axis_components(1, length_count)
            length = width_count * room.width + length_count * room.length
            total = model.NewIntVar(1, limit, context.new_name("shared_wall_total"))
            model.AddMaxEquality(total, [1, length])
            excess = model.NewIntVar(0, limit, context.new_name("shared_wall_excess"))
            model.AddMaxEquality(excess, [
                length - h_contact - v_contact - allowance,
                h_absent + v_absent,
                0,
            ])
            options.append(shared.ceil_ratio(
                context, base.PENALTY_MAX * excess, total, base.PENALTY_MAX,
                denominator_max=limit,
            ))
        if len(options) == 1:
            best = options[0]
        else:
            best = model.NewIntVar(0, base.PENALTY_MAX, context.new_name("shared_wall_best"))
            model.AddMinEquality(best, options)
        penalties.append(best)
        active.append(room.present)
    if not penalties:
        return 0
    count = model.NewIntVar(1, len(active), context.new_name("shared_wall_active_count"))
    model.AddMaxEquality(count, [1, sum(active)])
    return shared.ceil_ratio(
        context, sum(penalties), count, base.PENALTY_MAX,
        denominator_max=len(active),
    )


_ORIGINAL_CEIL = base.ceil_ratio
_ORIGINAL_CLUSTER = cluster.FloorClusterPositionConstraint.build_penalty
_ORIGINAL_SHARED_PENALTY = shared.SoftFullySharedWallConstraint.build_penalty


def _positive_dimension_guard(replacement):
    """Retain original behavior for degenerate prepared room domains.

    Eliminating unchosen ratio auxiliaries is valid when present room sides are
    at least one integer unit: each group's excess is then at most its length.
    Extremely small positive public inputs may round to zero because preparation
    uses a rounding tolerance. In that domain the original unchosen ratios can
    impose extra feasibility restrictions; preserve them by using the original.
    """
    def guarded(self, context, settings):
        if any(room.min_width < 1 or room.min_length < 1
               for room in context.problem.rooms):
            return _ORIGINAL_SHARED_PENALTY(self, context, settings)
        return replacement(self, context, settings)
    return guarded


def _ceil_linear(context, numerator, denominator, maximum, *, denominator_max=None):
    if type(denominator) is not int or denominator <= 0:
        return _ORIGINAL_CEIL(
            context, numerator, denominator, maximum,
            denominator_max=denominator_max,
        )
    result = context.model.NewIntVar(0, maximum, context.new_name("penalty"))
    context.model.Add(numerator <= denominator * result)
    context.model.Add(numerator >= denominator * result - denominator + 1)
    return result


def _ceil_product(context, numerator, denominator, maximum, *, denominator_max=None):
    if type(denominator) is int or denominator_max is None:
        return _ORIGINAL_CEIL(
            context, numerator, denominator, maximum,
            denominator_max=denominator_max,
        )
    result = context.model.NewIntVar(0, maximum, context.new_name("penalty"))
    product = context.model.NewIntVar(
        0, maximum * denominator_max, context.new_name("penalty_product")
    )
    context.model.AddMultiplicationEquality(product, [result, denominator])
    context.model.Add(product >= numerator)
    context.model.Add(product <= numerator + denominator - 1)
    return result


def _ceil_both(context, numerator, denominator, maximum, *, denominator_max=None):
    implementation = _ceil_linear if type(denominator) is int else _ceil_product
    return implementation(
        context, numerator, denominator, maximum,
        denominator_max=denominator_max,
    )


def _skip_zero_cluster(self, context, settings):
    horizontal = base.nonnegative_multiplier(settings, "horizontal_multiplier", self.key)
    front = base.nonnegative_multiplier(settings, "front_multiplier", self.key)
    base.require_room_types(
        settings.get("excluded_room_types", ()),
        "floor_cluster_position.excluded_room_types",
    )
    if horizontal == 0 and front == 0:
        return 0
    return _ORIGINAL_CLUSTER(self, context, settings)


VARIANTS = (
    "shared_wall_grouped", "shared_wall_axis_best", "ceil_linear", "ceil_product", "ceil_both",
    "cluster_zero",
)


def install(variant):
    """Install one variant or an iterable of variants; return restoration callable."""
    variants = (variant,) if isinstance(variant, str) else tuple(variant)
    unknown = set(variants) - set(VARIANTS)
    if unknown:
        raise ValueError(f"Unknown soft variants: {sorted(unknown)}")
    restorations = []
    if {"shared_wall_grouped", "shared_wall_axis_best"}.issubset(variants):
        raise ValueError("Select one shared-wall formulation at a time")
    if "shared_wall_grouped" in variants:
        owner = shared.SoftFullySharedWallConstraint
        restorations.append((owner, "build_penalty", owner.build_penalty))
        owner.build_penalty = _positive_dimension_guard(grouped_shared_wall_penalty)
    if "shared_wall_axis_best" in variants:
        owner = shared.SoftFullySharedWallConstraint
        restorations.append((owner, "build_penalty", owner.build_penalty))
        owner.build_penalty = _positive_dimension_guard(axis_best_shared_wall_penalty)
    if "cluster_zero" in variants:
        owner = cluster.FloorClusterPositionConstraint
        restorations.append((owner, "build_penalty", owner.build_penalty))
        owner.build_penalty = _skip_zero_cluster
    ratio_variants = set(variants) & {"ceil_linear", "ceil_product", "ceil_both"}
    if ratio_variants:
        if len(ratio_variants) != 1:
            raise ValueError("Use ceil_both to combine constant/variable formulations")
        replacement = {
            "ceil_linear": _ceil_linear,
            "ceil_product": _ceil_product,
            "ceil_both": _ceil_both,
        }[next(iter(ratio_variants))]
        # Imports in each constraint bind ceil_ratio locally; patch only the exact
        # original function, and retain every prior binding for restoration.
        for name, module in tuple(sys.modules.items()):
            if name.startswith("fpg_core.floor_plan_solver.constraints") and (
                getattr(module, "ceil_ratio", None) is _ORIGINAL_CEIL
            ):
                restorations.append((module, "ceil_ratio", _ORIGINAL_CEIL))
                module.ceil_ratio = replacement

    def restore():
        for owner, name, old in reversed(restorations):
            setattr(owner, name, old)
    return restore
