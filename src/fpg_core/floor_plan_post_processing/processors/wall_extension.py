from __future__ import annotations

from collections import Counter
from itertools import combinations, product
from math import floor
from typing import cast

from shapely.geometry import LineString, Polygon, box
from shapely.ops import linemerge, unary_union

from ...domain import ExecutionMode, RoomRole, RoomType
from ...geometry_analysis import (
    detect_recesses,
    detect_voids,
    exterior_profile,
    is_rectilinear,
    lines,
    occupied_footprint,
    polygons,
    shared_boundary,
)
from ..config import WallExtensionConfig
from ..contracts import (
    FloorPlanProcessor,
    ProcessorOutcome,
    ProcessorStatus,
    RepairDiagnostic,
)
from ..geometry import from_shapely, to_shapely
from ..protection import candidate_protection
from .extension_quality import extension_quality, room_flexibility


def _problems(footprint, config, tolerance):
    pockets = [
        p
        for p in detect_voids(footprint)
        if p.area + tolerance >= config.min_pocket_area
    ]
    recesses = []
    for recess in detect_recesses(footprint, tolerance):
        if (
            recess.depth > recess.entrance.length * config.max_recess_ratio + tolerance
            or recess.branch_count > config.max_recess_levels
            or any(
                section.depth > section.width * config.max_recess_ratio + tolerance
                or section.level > config.max_recess_levels
                for section in recess.sections
            )
        ):
            recesses.append(recess.polygon)
    steps = []
    for policy in config.exterior_steps:
        profile = exterior_profile(footprint, policy.direction)
        for step in profile.steps:
            if (
                step.depth + tolerance >= policy.minimum_depth
                and min(step.before.length, step.after.length) + tolerance
                >= policy.minimum_segment_length
                and len(profile.steps) <= policy.preferred_max_steps
            ):
                continue
            before, after = step.before, step.after
            low_side = policy.direction in ("front", "left")
            inner = before if (before.position > after.position) == low_side else after
            low, high = sorted((before.position, after.position))
            if policy.direction in ("front", "back"):
                region = box(inner.start, low, inner.end, high)
            else:
                region = box(low, inner.start, high, inner.end)
            region = region.difference(footprint)
            if any(region.intersection(recess).area > tolerance for recess in recesses):
                continue
            steps.extend(polygons(region))
    return pockets, recesses, steps


def _recess_severity(footprint, tolerance):
    recesses = detect_recesses(footprint, tolerance)
    return (
        max(
            (
                max(
                    (
                        recess.depth / recess.entrance.length,
                        *(section.depth / section.width for section in recess.sections),
                    )
                )
                for recess in recesses
            ),
            default=0,
        ),
        max((recess.branch_count for recess in recesses), default=0),
        max(
            (section.level for recess in recesses for section in recess.sections),
            default=0,
        ),
    )


def _patches(room, target, maximum, minimum, grid, tolerance, *,
             area_headroom=None, depth_caps=(), max_ratio=1.0,
             hallway_width=None, hallway_widening_width=40.0, hallway_widening_depth=10.0):
    """Generate bounded, target-contained rectangular additions from contact walls."""
    seen = set()
    vertices = [p for poly in polygons(target) for p in poly.exterior.coords]
    contacts = lines(shared_boundary(room, target))
    merged = lines(linemerge(contacts)) if len(contacts) > 1 else contacts
    for contact in merged:
        coordinates = list(contact.simplify(0).coords)
        for a, b in zip(coordinates, coordinates[1:], strict=False):
            segment = LineString((a, b))
            if segment.length + tolerance < minimum:
                continue
            horizontal = abs(a[1] - b[1]) <= tolerance
            axis = 0 if horizontal else 1
            normal = 1 - axis
            start, end = sorted((a[axis], b[axis]))
            position = a[normal]
            cuts = sorted({start, end, *(p[axis] for p in vertices if start < p[axis] < end),
                           *(v for v in (start + minimum, end - minimum,
                              *(round((start + (end-start)*f)/grid)*grid for f in (0.25, 0.5, 0.75)))
                             if start < v < end)})
            if hallway_width is not None:
                # Explicitly sample exact corridor widths, not just arbitrary wall cuts.
                cuts = sorted(set(cuts) | {
                    cut + sign * width
                    for cut in cuts for sign in (-1, 1)
                    for width in (hallway_width, hallway_widening_width)
                    if start < cut + sign * width < end
                })
            spans = sorted(
                ((lo, hi) for i, lo in enumerate(cuts[:-1]) for hi in cuts[i+1:]
                 if hi-lo+tolerance >= minimum),
                key=lambda span: (
                    hallway_width is not None and abs(span[1]-span[0]-hallway_width) > tolerance,
                    -(span[1]-span[0]), span,
                ),
            )
            base_depths = {maximum, maximum/2, *depth_caps,
                           *(abs(p[normal] - position) for p in vertices)}
            for lo, hi in spans:
                width = hi - lo
                maximum_depth = maximum
                if hallway_width is not None:
                    if width + tolerance < hallway_width:
                        continue
                    if abs(width - hallway_width) > tolerance:
                        if width > hallway_widening_width + tolerance:
                            continue
                        maximum_depth = min(maximum, hallway_widening_depth)
                if area_headroom is not None:
                    maximum_depth = min(maximum_depth, area_headroom / width)
                limits = {*base_depths, maximum_depth, width * max_ratio}
                depths = sorted({floor(v/grid + tolerance)*grid for v in limits
                                 if v > tolerance and v <= maximum_depth+tolerance}, reverse=True)
                for depth in depths:
                    if depth <= tolerance:
                        continue
                    for sign in (-1, 1):
                        low, high = sorted((position, position + sign*depth))
                        patch = box(lo, low, hi, high) if horizontal else box(low, lo, high, hi)
                        if patch.bounds in seen:
                            continue
                        if target.buffer(tolerance).covers(patch) and all(
                            abs(v/grid-round(v/grid)) <= tolerance for v in patch.bounds
                        ):
                            seen.add(patch.bounds)
                            yield patch


class WallExtensionProcessor(FloorPlanProcessor):
    processor_id = "wall_extension"
    description = "Repair detected footprint problems through bounded room expansion."
    config_type = WallExtensionConfig

    def is_applicable(self, floor_plan, context, config):
        config = cast(WallExtensionConfig, config)
        if config.transformation_version in floor_plan.applied_transformations:
            return False, "this transformation version was already applied"
        if context.specification is None or context.solver_config is None:
            return (
                False,
                "specification and solver configuration are required for safe repair",
            )
        if any(
            not is_rectilinear(
                tuple((point.x, point.y) for point in room.boundary.points),
                context.numeric.tolerance,
            )
            for room in floor_plan.rooms
            if room.role is RoomRole.STANDARD
        ):
            return False, "repair requires rectilinear rooms"
        return True, "applicable"

    def process(self, floor_plan, context, config):
        config = cast(WallExtensionConfig, config)
        tolerance = context.numeric.tolerance
        rooms = sorted((r for r in floor_plan.rooms if r.role is RoomRole.STANDARD),
                       key=lambda r: str(r.id))
        shapes = {r.id: to_shapely(r.boundary) for r in rooms}
        originals = dict(shapes)
        allowed = to_shapely(floor_plan.boundary)
        rules = {rule.room_type: rule for rule in config.rules}
        specs = {item.id: item for item in context.specification.rooms}
        debug = context.mode is ExecutionMode.DEBUG
        diagnostics = []
        rejected = Counter()
        affected = set()
        evaluated = 0
        termination = "iteration limit"
        grid = context.numeric.grid_size
        budget = config.max_candidate_evaluations
        per_room_limit = max(16, min(120, budget // max(1, len(rooms))))

        def record(kind, room_id=None, shape=None, detail="", *, walls=(), **metrics):
            if debug:
                diagnostics.append(RepairDiagnostic(
                    kind, room_id, shape.bounds if shape is not None else None, detail,
                    tuple(shape.exterior.coords) if isinstance(shape, Polygon) else (),
                    shared_walls=walls, metrics=metrics,
                ))

        def flexibility(room):
            return room_flexibility(shapes[room.id], originals[room.id],
                                    specs.get(room.id), rules.get(room.room_type), config)

        def snapshot(phase, problems):
            if not debug:
                return
            for room in rooms:
                record("room_flexibility", room.id, shapes[room.id], phase=phase, **flexibility(room))
            for category, targets in zip(("pocket", "recess", "exterior_step"), problems, strict=True):
                for target in targets:
                    shared = [(r.id, line) for r in rooms
                              for line in lines(shared_boundary(shapes[r.id], target))
                              if line.length > tolerance]
                    diagnostics.append(RepairDiagnostic(
                        "problem" if phase == "before" else "remaining_problem",
                        bounds=target.bounds, detail=category,
                        geometry=tuple(target.exterior.coords),
                        associated_room_ids=tuple(dict.fromkeys(room_id for room_id, _ in shared)),
                        shared_walls=tuple((room_id, tuple(line.coords)) for room_id, line in shared),
                        metrics={"phase": phase, "area": target.area},
                    ))

        def reject(room_id, patch, reason, iteration):
            rejected[reason] += 1
            record("rejected", room_id, patch, reason, iteration=iteration)

        def measures(groups):
            return tuple(unary_union(group).area for group in groups)

        best = None

        def evaluate(options, category, target, iteration, problems, before, severity):
            """Evaluate the entire transaction, not intermediate joint states."""
            nonlocal best
            trial = dict(shapes)
            for room, _, candidate, _, _ in options:
                trial[room.id] = candidate
            for room, patch, _, _, _ in options:
                if any(patch.intersection(other).area > tolerance
                       for ident, other in trial.items() if ident != room.id):
                    reject(room.id, patch, "boundary or overlap", iteration)
                    return False
                reason = candidate_protection(
                    floor_plan, context, shapes, trial, room.id,
                    area_excess=config.max_area_excess, width_excess=config.max_width_excess,
                    hallway_originals=originals,
                )
                if reason:
                    reject(room.id, patch, reason, iteration)
                    return False
            trial_footprint = occupied_footprint(trial.values())
            after_problems = _problems(trial_footprint, config, tolerance)
            after = measures(after_problems)
            moved = any(part.difference(unary_union(previous)).area > tolerance
                        for previous, group in zip(problems, after_problems, strict=True)
                        for part in group)
            if (moved or any(a > b + tolerance for a, b in zip(after, before, strict=True))
                or any(a > b + tolerance for a, b in zip(
                    _recess_severity(trial_footprint, tolerance), severity, strict=True))
                or before[category] <= after[category] + tolerance):
                reject(options[0][0].id, options[0][1], "problem not improved", iteration)
                return False
            remaining = target.intersection(unary_union(after_problems[category])).area
            reduction = max(0.0, min(1.0, 1.0 - remaining / target.area))
            if reduction <= tolerance:
                return False
            quality = sum(option[3] for option in options) / len(options)
            score = 0.75 * reduction + 0.25 * quality - 0.06 * (len(options) - 1)
            for room, patch, _, _, metrics in options:
                walls = tuple((room.id, tuple(line.coords)) for line in
                              lines(shared_boundary(shapes[room.id], patch)))
                record("candidate", room.id, patch, "valid repair", iteration=iteration,
                       transaction=evaluated, walls=walls, score=score,
                       room_count=len(options), reduction=reduction, **metrics)
            rank = (-category, score, -len(options), -sum(o[1].area for o in options))
            if best is None or rank > best[0]:
                best = (rank, options, score, evaluated)
            return remaining <= tolerance

        snapshot("before", _problems(occupied_footprint(shapes.values()), config, tolerance))
        for iteration in range(config.max_iterations):
            footprint = occupied_footprint(shapes.values())
            problems = _problems(footprint, config, tolerance)
            if not any(problems):
                termination = "no remaining problems"
                break
            before = measures(problems)
            severity = _recess_severity(footprint, tolerance)
            best = None

            for category, targets in enumerate(problems):
                for target in sorted(targets, key=lambda item: (-item.area, item.bounds)):
                    alternatives = {}
                    full_single = False
                    participants = sorted(rooms, key=lambda room, target=target: (
                        -float(flexibility(room)["score"]),
                        -shared_boundary(shapes[room.id], target).length, str(room.id)))
                    for room in participants:
                        rule = rules.get(room.room_type)
                        spec = specs.get(room.id)
                        if rule is None or spec is None or evaluated >= budget:
                            continue
                        current = shapes[room.id]
                        if shared_boundary(current, target).length <= tolerance:
                            continue
                        info = flexibility(room)
                        headroom = float(info["area_headroom"])
                        if headroom <= tolerance:
                            continue
                        hallway = room.room_type is RoomType.HALLWAY
                        bounds = originals[room.id].bounds
                        hallway_width = min(bounds[2] - bounds[0], bounds[3] - bounds[1]) if hallway else None
                        minimum = max(config.hallway_min_extension_width, hallway_width) if hallway else config.min_contact_length
                        if category == 0 and not hallway:
                            minimum = min(minimum, grid)
                        depth_caps = (config.hallway_min_extension_depth if hallway else config.min_extension_depth,
                                      (bounds[2] - bounds[0]) * config.max_central_depth_fraction,
                                      (bounds[3] - bounds[1]) * config.max_central_depth_fraction)
                        pool = []
                        for index, patch in enumerate(_patches(
                            current, target, rule.max_distance, minimum, grid, tolerance,
                            area_headroom=headroom, depth_caps=depth_caps,
                            max_ratio=config.max_partial_depth_to_width,
                            hallway_width=hallway_width,
                            hallway_widening_width=config.hallway_max_widening_width,
                            hallway_widening_depth=config.hallway_max_widening_depth,
                        )):
                            if evaluated >= budget or index >= per_room_limit:
                                break
                            evaluated += 1
                            if patch.area > headroom + tolerance or not allowed.buffer(tolerance).covers(patch) or any(
                                patch.intersection(other).area > tolerance for other in shapes.values()
                            ):
                                reject(room.id, patch, "boundary, overlap or area capacity", iteration)
                                continue
                            candidate = unary_union((current, patch)).simplify(0)
                            if not isinstance(candidate, Polygon) or not candidate.is_valid or candidate.interiors or not is_rectilinear(
                                tuple(candidate.exterior.coords)[:-1], tolerance
                            ):
                                reject(room.id, patch, "invalid room polygon", iteration)
                                continue
                            reason, quality, metrics = extension_quality(
                                originals[room.id], candidate, room.room_type, rule, config, tolerance)
                            if reason:
                                reject(room.id, patch, reason, iteration)
                                continue
                            quality = 0.8 * quality + 0.2 * float(info["score"])
                            option = (room, patch, candidate, quality, dict(metrics, wall_score=quality))
                            pool.append(option)
                            if evaluate((option,), category, target, iteration, problems, before, severity):
                                full_single = True
                        if pool:
                            # Retain both high-coverage options and balanced split options.
                            large = sorted(pool, key=lambda o, area=target.area: (o[1].area / area + o[3] * 0.2, o[1].bounds), reverse=True)[:4]
                            balanced = sorted(pool, key=lambda o, area=target.area: (abs(o[1].area / area - 0.5), -o[3], o[1].bounds))[:4]
                            alternatives[room.id] = large + [o for o in balanced if o not in large]
                    # Joint repair is a bounded fallback, not a combinatorial search.
                    if not full_single:
                        for left, right in combinations(alternatives.values(), 2):
                            for a, b in product(left, right):
                                if evaluated >= budget:
                                    break
                                if a[1].intersection(b[1]).area > tolerance:
                                    continue
                                evaluated += 1
                                evaluate((a, b), category, target, iteration, problems, before, severity)
                            if evaluated >= budget:
                                break
                    if evaluated >= budget:
                        break
                if evaluated >= budget:
                    break
            if best is None:
                termination = "candidate budget exhausted" if evaluated >= budget else "no beneficial candidate"
                break
            _, options, score, transaction = best
            for room, patch, candidate, _, metrics in options:
                walls = tuple((room.id, tuple(line.coords)) for line in
                              lines(shared_boundary(shapes[room.id], patch)))
                room.boundary = from_shapely(candidate, tolerance)
                shapes[room.id] = candidate
                affected.add(room.id)
                record("accepted", room.id, patch, "applied repair", iteration=iteration,
                       score=score, transaction=transaction, walls=walls,
                       room_count=len(options), **metrics)
            if evaluated >= budget:
                termination = "candidate budget exhausted"
                break

        remaining = _problems(occupied_footprint(shapes.values()), config, tolerance)
        if not any(remaining):
            termination = "no remaining problems"
        snapshot("after", remaining)
        floor_plan.applied_transformations.add(config.transformation_version)
        return ProcessorOutcome(
            ProcessorStatus.CHANGED if affected else ProcessorStatus.NO_CHANGE,
            "repaired footprint" if affected else "no beneficial repair found",
            tuple(sorted(affected, key=str)),
            metrics={"rooms_modified": len(affected), "candidates_evaluated": evaluated,
                     "termination": termination, "remaining_problems": sum(len(group) for group in remaining),
                     **{"rejected: " + key: count for key, count in sorted(rejected.items())}},
            diagnostics=tuple(diagnostics),
        )
