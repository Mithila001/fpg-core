"""Complete shared contact reuse, isolated from the frozen geometry candidates.

``restore = install('shared_contacts')`` installs the already-reviewed compact
projection cache and changes only HallwayEfficiency's contact construction.
Production sources are never modified. Call restore after model construction.
"""
from __future__ import annotations

from fpg_core.domain import RoomType
from fpg_core.floor_plan_solver.constraints import h_fully_shared_wall as shared
from fpg_core.floor_plan_solver.constraints.room_specific import s_hallway_efficiency as efficiency
import geometry_candidates


def shared_contact_hallway_penalty(self, context, settings):
    hallway_types = efficiency.require_room_types(
        settings.get("hallway_room_types", (RoomType.HALLWAY,)),
        "hallway_efficiency.hallway_room_types",
    )
    area_penalty_multiplier = self._non_negative_int(
        settings.get("area_penalty_multiplier", 1),
        "hallway_efficiency.area_penalty_multiplier",
    )
    hallways = tuple(r for r in context.room_variables.values() if r.room.room_type in hallway_types)
    if not hallways:
        return 0

    model, floor = context.model, context.problem.floor
    penalties = []
    if area_penalty_multiplier > 0:
        area = sum(hallway.area for hallway in hallways)
        area_penalty = efficiency.ceil_ratio(
            context, efficiency.PENALTY_MAX * area, floor.area, efficiency.PENALTY_MAX
        )
        penalties.append((area_penalty, area_penalty_multiplier))

    exposed_lengths, perimeters = [], []
    for hallway in hallways:
        perimeter = 2 * (hallway.width + hallway.length)
        perimeters.append(perimeter)
        contacts = []
        for other in context.room_variables.values():
            if other is hallway:
                continue
            x_overlap = efficiency._interval_overlap(
                context, hallway.x, hallway.x_end, other.x, other.x_end,
                floor.width, "wall_x_overlap", hallway, other,
            )
            y_overlap = efficiency._interval_overlap(
                context, hallway.y, hallway.y_end, other.y, other.y_end,
                floor.length, "wall_y_overlap", hallway, other,
            )
            for first_face, second_face, overlap, axis_limit in (
                (hallway.x, other.x_end, y_overlap, floor.length),
                (hallway.x_end, other.x, y_overlap, floor.length),
                (hallway.y, other.y_end, x_overlap, floor.width),
                (hallway.y_end, other.y, x_overlap, floor.width),
            ):
                # Old amount is exactly 0 or overlap, whose axis-specific bound
                # is already <= max(width,length). Reuse that same exact value.
                contacts.append(shared._touching_overlap(
                    context, first_face, second_face, overlap, axis_limit
                ))
        exposed = model.NewIntVar(
            0, 2 * (floor.width + floor.length), context.new_name("hallway_exposed_wall")
        )
        model.Add(exposed == perimeter - sum(contacts))
        exposed_lengths.append(exposed)

    perimeter_limit = len(hallways) * 2 * (floor.width + floor.length)
    perimeter_total = model.NewIntVar(
        1, perimeter_limit, context.new_name("hallway_perimeter_total")
    )
    model.Add(perimeter_total == sum(perimeters))
    wall_penalty = efficiency.ceil_ratio(
        context, efficiency.PENALTY_MAX * sum(exposed_lengths),
        perimeter_total, efficiency.PENALTY_MAX,
        denominator_max=perimeter_limit,
    )
    return efficiency.average_penalties(context, [*penalties, (wall_penalty, 1)])


def install(mode: str = "shared_contacts"):
    if mode != "shared_contacts":
        raise ValueError(f"Unknown contact candidate: {mode}")
    restore_geometry = geometry_candidates.install("projection_compact_cached")
    owner = efficiency.HallwayEfficiencyConstraint
    original = owner.build_penalty
    owner.build_penalty = shared_contact_hallway_penalty

    def restore():
        owner.build_penalty = original
        restore_geometry()

    return restore
