from __future__ import annotations

from ..exceptions import InvalidProfileError
from .base import PENALTY_MAX, ceil_ratio
from .exposure import _and, _le, _or, exposure_literal


def apply_rules(context, settings, key, *, soft=False):
    rules = settings["rules"]
    penalties = []
    for rule in rules:
        ident = rule["id"]
        types = rule["room_types"]
        policy = rule["match"]["policy"]
        count = rule["match"].get("count")

        def validate_span(node, ident=ident):
            if "all" in node or "any" in node:
                for child in node.get("all", node.get("any", ())):
                    validate_span(child)
            elif node["coverage"] == "minimum_continuous_length":
                span = (
                    context.problem.floor.width
                    if node["side"] in ("front", "back")
                    else context.problem.floor.length
                )
                if context.problem.scale.minimum_length(node["minimum_length"]) > span:
                    raise InvalidProfileError(
                        f"{key}.{ident}: minimum_length exceeds floor span"
                    )

        validate_span(rule["requirement"])

        def requirement(node, room):
            if "all" in node or "any" in node:
                op = "all" if "all" in node else "any"
                values = [requirement(child, room) for child in node[op]]
                return _and(context, values) if op == "all" else _or(context, values)
            if node["coverage"] == "not_full_wall":
                # Reuse the exact full-wall literal. A partial obstruction
                # suffices; no continuous-segment search is needed.
                exposed = exposure_literal(context, room, node["side"])
                return _and(context, [room.present, exposed.Not()])
            if node["coverage"] in ("any_segment", "no_exposure"):
                # One integer coordinate step represents any positive-length
                # segment, regardless of the configured coordinate scale.
                exposed = exposure_literal(context, room, node["side"], 1)
                if node["coverage"] == "no_exposure":
                    # Absent optional rooms must never qualify for at_least.
                    return _and(context, [room.present, exposed.Not()])
                return exposed
            if node["coverage"] == "minimum_or_full_wall":
                side = node["side"]
                minimum = context.problem.scale.minimum_length(node["minimum_length"])
                horizontal = side in ("front", "back")
                span = context.problem.floor.width if horizontal else context.problem.floor.length
                if minimum >= span:
                    return exposure_literal(context, room, side)
                length = room.width if horizontal else room.length
                short = _le(context, length, minimum)
                full = exposure_literal(context, room, side)
                partial = exposure_literal(context, room, side, minimum)
                return _or(context, [
                    _and(context, [short, full]),
                    _and(context, [short.Not(), partial]),
                ])
            minimum = (
                context.problem.scale.minimum_length(node["minimum_length"])
                if node["coverage"] == "minimum_continuous_length"
                else None
            )
            return exposure_literal(context, room, node["side"], minimum)

        rooms = [
            room
            for room in context.room_variables.values()
            if room.room.room_type in types
        ]
        if not rooms:
            if soft or policy == "all":
                continue
            context.require(context.model.AddBoolOr([]))
            continue
        qualified = [requirement(rule["requirement"], room) for room in rooms]
        if not soft:
            if policy == "all":
                for room, value in zip(rooms, qualified, strict=True):
                    constraint = context.require(context.model.Add(value == 1))
                    if room.optional:
                        constraint.OnlyEnforceIf(room.present)
            else:
                context.require(context.model.Add(sum(qualified) >= count))
            continue
        if policy == "all":
            qualified = [
                _or(context, [room.present.Not(), value])
                for room, value in zip(rooms, qualified, strict=True)
            ]
            satisfied = _and(context, qualified)
        else:
            satisfied = context.model.NewBoolVar(context.new_name("exposure_count"))
            context.model.Add(sum(qualified) >= count).OnlyEnforceIf(satisfied)
            context.model.Add(sum(qualified) < count).OnlyEnforceIf(satisfied.Not())
        present = _or(context, [room.present for room in rooms])
        violation = _and(context, [present, satisfied.Not()])
        penalties.append(violation)
    return penalties


class HardExteriorWallExposure:
    key = "exterior_wall_exposure"
    supports_assumptions = True

    def apply(self, context, settings):
        apply_rules(context, settings, self.key)


class SoftExteriorWallExposure:
    key = "exterior_wall_exposure"

    def build_penalty(self, context, settings):
        misses = apply_rules(context, settings, self.key, soft=True)
        return (
            ceil_ratio(context, PENALTY_MAX * sum(misses), len(misses), PENALTY_MAX)
            if misses
            else 0
        )
