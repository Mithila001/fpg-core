from __future__ import annotations

from collections import Counter, deque
from itertools import combinations, islice, product
from math import floor
from typing import cast

from shapely.geometry import LineString, Polygon, box
from shapely.ops import linemerge, unary_union

from ...domain import ExecutionMode, RoomRole, RoomType
from ...geometry_analysis import (
    detect_recesses,
    detect_voids,
    is_rectilinear,
    lines,
    occupied_footprint,
    polygons,
    shared_boundary,
)
from ...geometry_analysis.exterior_profile import _exterior_profiles
from ..config import WallExtensionConfig
from ..contracts import (
    FloorPlanProcessor,
    ProcessorOutcome,
    ProcessorStatus,
    RepairDiagnostic,
)
from ..geometry import from_shapely, to_shapely
from ..protection import candidate_protection
from .extension_quality import (
    _original_geometry,
    expansion_flexibility,
    extension_quality,
    room_flexibility,
)


def _bad_section(section, config, tolerance):
    return (
        section.depth > section.width * config.max_recess_ratio + tolerance
        or section.level > config.max_recess_levels
    )


def _rectangular_sections(geometry, tolerance):
    """Partition rectilinear regions without adding space or overlapping targets.

    Sweep in both axes, coalescing adjacent slabs with identical cross-sections.
    Prefer fewer rectangles, then a partition that isolates thinner sections.
    """
    result = []
    for polygon in polygons(geometry):
        polygon = polygon.simplify(0)
        if polygon.area <= tolerance:
            continue
        bounding_box = box(*polygon.bounds)
        if polygon.equals(bounding_box):
            result.append(bounding_box)
            continue
        partitions = []
        for axis in (0, 1):
            normal = 1 - axis
            bounds = polygon.bounds
            cuts = sorted({p[axis] for ring in (polygon.exterior, *polygon.interiors)
                           for p in ring.coords})
            finished = []
            active = {}
            for start, end in zip(cuts, cuts[1:], strict=False):
                slab = (box(start, bounds[1], end, bounds[3]) if axis == 0
                        else box(bounds[0], start, bounds[2], end))
                next_active = {}
                for part in polygons(polygon.intersection(slab)):
                    if part.area <= tolerance:
                        continue
                    p = part.bounds
                    key = (p[normal], p[normal + 2])
                    previous = active.pop(key, None)
                    if previous is not None and abs(previous.bounds[axis + 2] - p[axis]) <= tolerance:
                        old = previous.bounds
                        p = (min(old[0], p[0]), min(old[1], p[1]),
                             max(old[2], p[2]), max(old[3], p[3]))
                    elif previous is not None:
                        finished.append(previous)
                    next_active[key] = box(*p)
                finished.extend(active.values())
                active = next_active
            finished.extend(active.values())
            # Never approximate a non-rectilinear target with bounding boxes.
            if unary_union(finished).symmetric_difference(polygon).area <= tolerance:
                partitions.append(finished)
        if not partitions:
            # Defensive fallback: retain the original region rather than add
            # area outside it. Normal processor input is rectilinear.
            result.append(polygon)
            continue
        def partition_key(parts):
            return (len(parts), tuple(sorted(
                min(p.bounds[2] - p.bounds[0], p.bounds[3] - p.bounds[1])
                for p in parts)), tuple(sorted(p.bounds for p in parts)))
        result.extend(min(partitions, key=partition_key))
    return sorted(result, key=lambda p: p.bounds)


def _recess_defect_geometry(recess, config, tolerance):
    # A blind narrow arm can make an otherwise acceptable bay fail the
    # overall depth or nesting test. Repair the offending sections first.
    sections = [s.polygon for s in recess.sections if _bad_section(s, config, tolerance)]
    return unary_union(sections) if sections else recess.polygon


def _bad_recesses(footprint, config, tolerance):
    return [
        recess for recess in detect_recesses(footprint, tolerance)
        if (
            recess.depth > recess.entrance.length * config.max_recess_ratio + tolerance
            or recess.branch_count > config.max_recess_levels
            or any(_bad_section(section, config, tolerance) for section in recess.sections)
        )
    ]


def _exterior_step_targets(footprint, policy, tolerance, profile):
    """Only target short inward shelves in a local cluster, not ordinary offsets."""
    clusters = []
    for step in profile.steps:
        if (clusters and clusters[-1][-1].after is step.before
                and step.before.length < policy.minimum_segment_length - tolerance):
            clusters[-1].append(step)
        else:
            clusters.append([step])
    horizontal = policy.direction in ("front", "back")
    outward = -1 if policy.direction in ("front", "left") else 1
    for cluster in clusters:
        crowded = len(cluster) > max(2, policy.preferred_max_steps)
        for first, second in zip(cluster, cluster[1:]):
            middle = first.after
            outside = [s.position for s in (first.before, second.after)
                       if outward * (s.position - middle.position) > tolerance]
            if not outside:
                # An outward projection cannot be removed by filling a local shelf.
                continue
            # A simple shallow U-shaped bay is acceptable. Only a crowded
            # sequence or a short stair with a small offset is a step defect.
            small_stair = (
                len(outside) == 1
                and min(first.depth, second.depth) < policy.minimum_depth - tolerance
            )
            if not crowded and not small_stair:
                continue
            level = min(outside, key=lambda p: abs(p - middle.position))
            low, high = sorted((level, middle.position))
            region = (box(middle.start, low, middle.end, high) if horizontal
                      else box(low, middle.start, high, middle.end))
            yield from polygons(region.difference(footprint))


def _problems(footprint, config, tolerance, *, bad_recesses=None):
    pocket_geometry = unary_union([
        p for p in detect_voids(footprint)
        if p.area + tolerance >= config.min_pocket_area
    ])
    if bad_recesses is None:
        bad_recesses = _bad_recesses(footprint, config, tolerance)
    recess_geometry = unary_union([
        _recess_defect_geometry(r, config, tolerance) for r in bad_recesses
    ])
    steps = []
    profiles = _exterior_profiles(footprint, tuple(p.direction for p in config.exterior_steps))
    for policy in config.exterior_steps:
        for region in _exterior_step_targets(footprint, policy, tolerance, profiles[policy.direction]):
            # Do not reintroduce the acceptable part of a recess as a step.
            if not any(region.intersection(r.polygon).area > tolerance for r in bad_recesses):
                steps.append(region)
    return (
        _rectangular_sections(pocket_geometry, tolerance),
        _rectangular_sections(recess_geometry, tolerance),
        _rectangular_sections(unary_union(steps), tolerance),
    )


def _recess_severity(recesses):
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


def _analyze_footprint(footprint, config, tolerance):
    """Reuse the exact same recess classification for targets and severity."""
    recesses = _bad_recesses(footprint, config, tolerance)
    return _problems(footprint, config, tolerance, bad_recesses=recesses), recesses


def _remaining_defect_area(target, groups):
    return target.intersection(unary_union([p for group in groups for p in group])).area


def _round_robin(sources):
    """Give every active source one opportunity before taking another from it."""
    active = deque(iter(source) for source in sources)
    while active:
        source = active.popleft()
        try:
            value = next(source)
        except StopIteration:
            continue
        active.append(source)
        yield value


def _patches(room, target, maximum, minimum, grid, tolerance, *,
             area_headroom=None, depth_caps=(), max_ratio=1.0,
             hallway_width=None, hallway_widening_width=40.0, hallway_widening_depth=10.0,
             contact_geometry=None, target_buffer=None):
    """Generate bounded, target-contained rectangular additions from contact walls."""
    seen = set()
    vertices = [p for poly in polygons(target) for p in poly.exterior.coords]
    if contact_geometry is None:
        contact_geometry = shared_boundary(room, target)
    if target_buffer is None:
        target_buffer = target.buffer(tolerance)
    contacts = lines(contact_geometry)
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
                        if target_buffer.covers(patch) and all(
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
        if context.specification is None:
            return False, "room specification is required for safe repair"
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
        allowed_buffer = to_shapely(floor_plan.boundary).buffer(tolerance)
        original_geometry = {}
        # These two caches describe the current committed state, not trial shapes.
        flexibility_cache = {}
        old_contacts = {}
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
        per_room_limit = 120
        rounds_evaluated = 0
        rounds_budget_exhausted = 0

        def record(kind, room_id=None, shape=None, detail="", *, walls=(), **metrics):
            if debug:
                diagnostics.append(RepairDiagnostic(
                    kind, room_id, shape.bounds if shape is not None else None, detail,
                    tuple(shape.exterior.coords) if isinstance(shape, Polygon) else (),
                    shared_walls=walls, metrics=metrics,
                ))

        def flexibility(room):
            if room.id not in flexibility_cache:
                flexibility_cache[room.id] = room_flexibility(
                    shapes[room.id], originals[room.id],
                    specs.get(room.id), rules.get(room.room_type), config)
            return flexibility_cache[room.id]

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

        best = None

        def evaluate(options, category, target, iteration, previous_unions, before, severity):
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
                    allow_corridor_expansion=True, old_contacts=old_contacts,
                )
                if reason:
                    reject(room.id, patch, reason, iteration)
                    return False
            trial_footprint = occupied_footprint(trial.values())
            after_problems, after_recesses = _analyze_footprint(trial_footprint, config, tolerance)
            after_unions = tuple(unary_union(group) for group in after_problems)
            after = tuple(geometry.area for geometry in after_unions)
            moved = any(part.difference(previous).area > tolerance
                        for previous, group in zip(previous_unions, after_problems, strict=True)
                        for part in group)
            if (moved or any(a > b + tolerance for a, b in zip(after, before, strict=True))
                or any(a > b + tolerance for a, b in zip(
                    _recess_severity(after_recesses), severity, strict=True))
                or before[category] <= after[category] + tolerance):
                reject(options[0][0].id, options[0][1], "problem not improved", iteration)
                return False
            remaining = _remaining_defect_area(target, after_problems)
            if remaining > tolerance:
                reject(options[0][0].id, options[0][1], "target defect unresolved", iteration)
                return False
            reduction = 1.0
            quality = sum(option[3] for option in options) / len(options)
            micro = all(option[4].get("micro_repair", False) for option in options)
            score = 0.75 * reduction + 0.25 * quality - 0.06 * (len(options) - 1)
            for room, patch, _, _, metrics in options:
                walls = tuple((room.id, tuple(line.coords)) for line in
                              lines(shared_boundary(shapes[room.id], patch)))
                record("candidate", room.id, patch, "valid repair", iteration=iteration,
                       transaction=evaluated, walls=walls, score=score,
                       room_count=len(options), reduction=reduction, **metrics)
            rank = (-category, micro, score, -len(options), -sum(o[1].area for o in options))
            if best is None or rank > best[0]:
                best = (rank, options, score, evaluated)
            return True

        problems, recesses = _analyze_footprint(occupied_footprint(shapes.values()), config, tolerance)
        snapshot("before", problems)
        for iteration in range(config.max_iterations):
            if not any(problems):
                termination = "no remaining problems"
                break
            previous_unions = tuple(unary_union(group) for group in problems)
            before = tuple(geometry.area for geometry in previous_unions)
            severity = _recess_severity(recesses)
            best = None

            def target_order(item):
                x0, y0, x1, y1 = item.bounds
                thin = min(x1 - x0, y1 - y0) <= config.micro_repair_max_depth + tolerance
                return (not thin, -item.area, item.bounds)

            targets = [(category, target) for category, group in enumerate(problems)
                       for target in sorted(group, key=target_order)]
            round_budget = min(config.max_round_candidate_evaluations, budget - evaluated)
            if round_budget <= 0:
                termination = "candidate budget exhausted"
                break
            round_start = evaluated
            rounds_evaluated += 1
            # Reserve roughly a quarter of each target's initial fair share
            # for two-room trials, if needed. Unused slots flow to active targets.
            target_share = max(1, round_budget // len(targets))

            def search_target(category, target):
                nonlocal evaluated
                alternatives = {}
                full_single = False
                participants = []
                for room in rooms:
                    rule = rules.get(room.room_type)
                    if rule is None or room.id not in specs:
                        continue
                    current = shapes[room.id]
                    contact = shared_boundary(current, target)
                    if contact.length <= tolerance:
                        continue
                    info = flexibility(room)
                    if float(info["area_headroom"]) > tolerance:
                        participants.append((room, rule, info, contact))
                participants.sort(key=lambda entry: (
                    -float(entry[2]["score"]), -entry[3].length, str(entry[0].id)))
                target_buffer = target.buffer(tolerance) if participants else None

                def patches_for(room, rule, info, contact):
                    current = shapes[room.id]
                    hallway = room.room_type is RoomType.HALLWAY
                    bounds = originals[room.id].bounds
                    hallway_width = min(bounds[2] - bounds[0], bounds[3] - bounds[1]) if hallway else None
                    minimum = max(config.hallway_min_extension_width, hallway_width) if hallway else config.min_contact_length
                    if category == 0 and not hallway:
                        minimum = min(minimum, grid)
                    depth_caps = (
                        config.hallway_min_extension_depth if hallway else config.min_extension_depth,
                        (bounds[2] - bounds[0]) * config.max_central_depth_fraction,
                        (bounds[3] - bounds[1]) * config.max_central_depth_fraction,
                    )
                    patches = _patches(
                        current, target, rule.max_distance, minimum, grid, tolerance,
                        area_headroom=float(info["area_headroom"]), depth_caps=depth_caps,
                        max_ratio=config.max_partial_depth_to_width,
                        hallway_width=hallway_width,
                        hallway_widening_width=config.hallway_max_widening_width,
                        hallway_widening_depth=config.hallway_max_widening_depth,
                        contact_geometry=contact, target_buffer=target_buffer,
                    )
                    for patch in islice(patches, per_room_limit):
                        yield room, rule, info, patch

                def prepare_option(room, rule, info, patch):
                    current = shapes[room.id]
                    if (patch.area > float(info["area_headroom"]) + tolerance
                            or not allowed_buffer.covers(patch)
                            or any(patch.intersection(other).area > tolerance for other in shapes.values())):
                        reject(room.id, patch, "boundary, overlap or area capacity", iteration)
                        return None
                    candidate = unary_union((current, patch)).simplify(0)
                    if (not isinstance(candidate, Polygon) or not candidate.is_valid
                            or candidate.interiors or not is_rectilinear(
                                tuple(candidate.exterior.coords)[:-1], tolerance)):
                        reject(room.id, patch, "invalid room polygon", iteration)
                        return None
                    if room.id not in original_geometry:
                        original_geometry[room.id] = _original_geometry(originals[room.id])
                    reason, quality, metrics = extension_quality(
                        originals[room.id], candidate, room.room_type, rule, config, tolerance,
                        original_geometry=original_geometry[room.id])
                    if reason:
                        reject(room.id, patch, reason, iteration)
                        return None
                    local = expansion_flexibility(current, patch, info, config, tolerance)
                    quality = 0.8 * quality + 0.2 * float(local["expansion_flexibility"])
                    return room, patch, candidate, quality, dict(metrics, **local, wall_score=quality)

                pools = {room.id: [] for room, *_ in participants}
                singles = _round_robin(patches_for(*entry) for entry in participants)
                initial_limit = max(len(participants), target_share * 3 // 4)

                def check_single(item):
                    nonlocal full_single
                    room, rule, info, patch = item
                    option = prepare_option(room, rule, info, patch)
                    if option is not None:
                        pools[room.id].append(option)
                        if evaluate((option,), category, target, iteration, previous_unions, before, severity):
                            full_single = True

                # First sample each room fairly; leave room for joint repairs.
                for item in islice(singles, initial_limit if len(participants) > 1 else per_room_limit):
                    evaluated += 1
                    check_single(item)
                    yield None

                for room_id, pool in pools.items():
                    if pool:
                        large = sorted(pool, key=lambda o: (
                            o[1].area / target.area + o[3] * 0.2, o[1].bounds), reverse=True)[:4]
                        balanced = sorted(pool, key=lambda o: (
                            abs(o[1].area / target.area - 0.5), -o[3], o[1].bounds))[:4]
                        alternatives[room_id] = large + [o for o in balanced if o not in large]
                if not full_single:
                    pairs = _round_robin(
                        product(left, right) for left, right in combinations(alternatives.values(), 2))
                    # Split remaining opportunities between joint trials and
                    # additional single candidates, without resampling either.
                    def joint_trials():
                        nonlocal evaluated
                        for a, b in pairs:
                            if a[1].intersection(b[1]).area > tolerance:
                                continue
                            evaluated += 1
                            evaluate((a, b), category, target, iteration, previous_unions, before, severity)
                            yield None

                    def more_singles():
                        nonlocal evaluated
                        for item in singles:
                            evaluated += 1
                            check_single(item)
                            yield None

                    yield from _round_robin((joint_trials(), more_singles()))
                else:
                    for item in singles:
                        evaluated += 1
                        check_single(item)
                        yield None

            # A large or difficult early target cannot consume the entire
            # round before later targets receive a candidate evaluation.
            search = _round_robin(search_target(category, target) for category, target in targets)
            for _ in islice(search, round_budget):
                pass
            search.close()
            round_exhausted = evaluated - round_start >= round_budget
            if round_exhausted:
                rounds_budget_exhausted += 1
            if best is None:
                if evaluated >= budget:
                    termination = "candidate budget exhausted"
                elif round_exhausted:
                    termination = "round candidate budget exhausted"
                else:
                    termination = "no beneficial candidate"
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
            # A commit is the only point where the before-state can change.
            flexibility_cache.clear()
            old_contacts.clear()
            problems, recesses = _analyze_footprint(
                occupied_footprint(shapes.values()), config, tolerance)
            if evaluated >= budget:
                termination = "candidate budget exhausted"
                break

        remaining = problems
        if not any(remaining):
            termination = "no remaining problems"
        snapshot("after", remaining)
        floor_plan.applied_transformations.add(config.transformation_version)
        return ProcessorOutcome(
            ProcessorStatus.CHANGED if affected else ProcessorStatus.NO_CHANGE,
            "repaired footprint" if affected else "no beneficial repair found",
            tuple(sorted(affected, key=str)),
            metrics={"rooms_modified": len(affected), "candidates_evaluated": evaluated,
                     "candidate_budget": budget, "round_candidate_budget": config.max_round_candidate_evaluations,
                     "repair_rounds": rounds_evaluated, "rounds_budget_exhausted": rounds_budget_exhausted,
                     "termination": termination, "remaining_problems": sum(len(group) for group in remaining),
                     **{"rejected: " + key: count for key, count in sorted(rejected.items())}},
            diagnostics=tuple(diagnostics),
        )
