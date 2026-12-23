from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import ceil, floor
from typing import cast

from shapely.geometry import LineString, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from ...domain import ExecutionMode, RoomRole, RoomType, RoomWidthAxis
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


def _bad_section(section, ratio, config, tolerance):
    return (
        section.depth > section.width * ratio + tolerance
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
    sections = [s.polygon for s in recess.sections if _bad_section(s, config.required_recess_ratio, config, tolerance)]
    return unary_union(sections) if sections else recess.polygon


def _unacceptable(recess, ratio, config, tolerance):
    return (
        recess.depth > recess.entrance.length * ratio + tolerance
        or recess.branch_count > config.max_recess_levels
        or any(_bad_section(section, ratio, config, tolerance) for section in recess.sections)
    )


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


@dataclass(frozen=True)
class _FootprintAnalysis:
    required: tuple
    optional: list
    unions: tuple
    severity: tuple


def _recess_severity(recesses):
    return (
        max((max((r.depth / r.entrance.length,
                  *(s.depth / s.width for s in r.sections)))
             for r in recesses), default=0),
        max((r.branch_count for r in recesses), default=0),
        max((s.level for r in recesses for s in r.sections), default=0),
    )


def _analyze_footprint(footprint, config, tolerance):
    """Discover broadly, then distinguish mandatory defects from acceptable bays."""
    recesses = detect_recesses(footprint, tolerance)
    required_recesses = [
        r for r in recesses
        if _unacceptable(r, config.required_recess_ratio, config, tolerance)
    ]
    pocket = unary_union([p for p in detect_voids(footprint)
                           if p.area + tolerance >= config.min_pocket_area])
    recess = unary_union([_recess_defect_geometry(r, config, tolerance)
                          for r in required_recesses])
    profiles = _exterior_profiles(footprint, tuple(p.direction for p in config.exterior_steps))
    steps = unary_union([
        region for policy in config.exterior_steps
        for region in _exterior_step_targets(footprint, policy, tolerance, profiles[policy.direction])
        if not any(region.intersection(r.polygon).area > tolerance for r in required_recesses)
    ]).difference(unary_union((pocket, recess)))
    groups = tuple(_rectangular_sections(g, tolerance) for g in (pocket, recess, steps))
    unions = tuple(unary_union(group) for group in groups)
    optional = unary_union([
        r.polygon for r in recesses
        if _unacceptable(r, config.max_recess_ratio, config, tolerance)
    ]).difference(unary_union(unions))
    return _FootprintAnalysis(groups, _rectangular_sections(optional, tolerance),
                              unions, _recess_severity(required_recesses))


def _repair_rejection(before, after, target, category, tolerance):
    """Optional empty space is not a defect; required defects may not move or worsen."""
    for old, new, parts in zip(before.unions, after.unions, after.required, strict=True):
        if new.area > old.area + tolerance or any(
                part.difference(old).area > tolerance for part in parts):
            return "required defect created or worsened"
    if any(a > b + tolerance for a, b in zip(after.severity, before.severity, strict=True)):
        return "required recess severity worsened"
    if category < 3:
        if after.unions[category].area >= before.unions[category].area - tolerance:
            return "required defect not improved"
        if any(target.intersection(group).area > tolerance for group in after.unions):
            return "required target unresolved"
    elif target.intersection(unary_union(after.optional)).area >= (
            target.intersection(unary_union(before.optional)).area - tolerance):
        return "optional target not improved"
    return None


def _local_target_state(target, shapes, tolerance):
    """Exact geometry of rooms that can affect a local repair.

    Include neighbors of contacting rooms: their contacts are part of room
    protection, even if they do not border the target themselves.
    """
    region = target.buffer(tolerance)
    contacting = [shape for shape in shapes.values() if shape.intersects(region)]
    return tuple((room_id, shape.wkb) for room_id, shape in shapes.items()
                 if shape.intersects(region) or any(shape.intersects(room)
                                                    for room in contacting))


def _pocket_remains_required(target, trial_shapes, config, tolerance):
    """A sufficiently large connected empty part of an existing pocket
    must remain enclosed after additions-only repair.

    Use actual trial occupancy, not just the added patch area (a pocket may
    contain a separate occupied island). Leave threshold-edge cases and
    all recess/step classification to the complete footprint analysis.
    """
    occupied = unary_union([shape.intersection(target) for shape in trial_shapes
                            if shape.intersects(target)])
    remaining = target.difference(occupied)
    threshold = max(config.min_pocket_area, tolerance) + tolerance
    return any(part.area > threshold for part in polygons(remaining))


def _wall_coordinates(a, b):
    """Return tangential axis, interval, normal coordinate and outward sign (CCW)."""
    horizontal = a[1] == b[1]
    axis = 0 if horizontal else 1
    lo, hi = sorted((a[axis], b[axis]))
    sign = (-1 if b[0] > a[0] else 1) if horizontal else (1 if b[1] > a[1] else -1)
    return axis, lo, hi, a[1-axis], sign


@dataclass(frozen=True)
class _Contact:
    axis: int
    lo: float
    hi: float
    position: float
    sign: int
    original_lo: float
    original_hi: float
    advance: float

    @property
    def width(self):
        return self.hi - self.lo

    def full(self, tolerance):
        return (self.lo <= self.original_lo + tolerance
                and self.hi >= self.original_hi - tolerance)


def _contact_walls(current, original_walls, target, maximum, tolerance):
    """Map contacting current walls to the original outward-facing wall.

    A shifted full wall keeps FWA, but a new side of a partial protrusion does
    not gain a fresh original wall or a fresh cumulative distance allowance.
    """
    points = list(orient(current.simplify(0), sign=1.0).exterior.coords)
    for a, b in zip(points, points[1:], strict=False):
        axis, _, _, position, sign = _wall_coordinates(a, b)
        wall = LineString((a, b))
        for contact in lines(wall.intersection(target.boundary)):
            values = [p[axis] for p in contact.coords]
            start, end = min(values), max(values)
            matches = []
            for oa, ob, _ in original_walls:
                oaxis, olo, ohi, opos, osign = _wall_coordinates(oa, ob)
                if axis != oaxis or sign != osign:
                    continue
                advance = (position - opos) * sign
                lo, hi = max(start, olo), min(end, ohi)
                if -tolerance <= advance < maximum - tolerance and hi-lo > tolerance:
                    matches.append(_Contact(axis, lo, hi, position, sign, olo, ohi, max(0, advance)))
            if matches:
                yield min(matches, key=lambda c: (not c.full(tolerance), c.advance, -c.width, c.lo))


def _directional_patches(contact, current, original, target, spec, rule, info, config,
                         grid, tolerance, pocket=False):
    """Construct a few purposeful rectangles, never a Cartesian span/depth search."""
    axis, position, sign = contact.axis, contact.position, contact.sign
    normal = 1 - axis
    lo = ceil(contact.lo / grid - tolerance) * grid
    hi = floor(contact.hi / grid + tolerance) * grid
    if abs(position / grid - round(position / grid)) > tolerance or hi-lo <= tolerance:
        return
    hallway = rule.room_type is RoomType.HALLWAY
    bounds = original.bounds
    corridor = min(bounds[2]-bounds[0], bounds[3]-bounds[1])
    min_contact = (max(corridor, config.hallway_min_extension_width) if hallway
                   else min(config.min_contact_length, grid) if pocket else config.min_contact_length)
    if hi-lo + tolerance < min_contact:
        return
    spans = [(lo, hi)]
    if hallway:
        # Prefer the full available original wall, then an exact corridor at
        # either end; a wide wall can also offer a bounded widening.
        spans = []
        if hi-lo <= config.hallway_max_widening_width + tolerance or abs(hi-lo-corridor) <= tolerance:
            spans.append((lo, hi))
        if hi-lo + tolerance >= corridor:
            spans.extend(((lo, lo+corridor), (hi-corridor, hi)))
        widening = config.hallway_max_widening_width
        if hi-lo > widening > corridor:
            spans.extend(((lo, lo+widening), (hi-widening, hi)))
        spans = sorted(dict.fromkeys(spans), key=lambda p: (
            not (p[0] <= contact.original_lo + tolerance and p[1] >= contact.original_hi - tolerance),
            abs(p[1]-p[0]-corridor) > tolerance, -(p[1]-p[0]), p))
    target_bounds = target.bounds
    geometric_depth = ((target_bounds[normal+2] - position) if sign > 0
                       else (position - target_bounds[normal]))
    target_buffer = target.buffer(tolerance)
    for left, right in spans:
        width = right-left
        if width + tolerance < min_contact:
            continue
        full = left <= contact.original_lo + tolerance and right >= contact.original_hi - tolerance
        central = left > contact.original_lo + tolerance and right < contact.original_hi - tolerance
        limit = min(geometric_depth, rule.max_distance-contact.advance,
                    float(info["area_headroom"])/width)
        if hallway:
            if abs(width-corridor) > tolerance:
                if width > config.hallway_max_widening_width + tolerance:
                    continue
                limit = min(limit, config.hallway_max_widening_depth-contact.advance)
            minimum = config.hallway_min_extension_depth
        else:
            minimum = grid if full else config.min_extension_depth
            if not full:
                if width + tolerance < config.min_extension_width:
                    continue
                limit = min(limit, width*config.max_partial_depth_to_width-contact.advance)
                if width / (contact.original_hi-contact.original_lo) + tolerance < config.min_partial_wall_coverage:
                    limit = min(limit, config.min_extension_width-contact.advance)
                if central:
                    limit = min(limit, (bounds[normal+2]-bounds[normal])
                                * config.max_central_depth_fraction-contact.advance)
            # Bound the room specification's measured width when this wall
            # expands that axis. The shared protection remains authoritative.
            cb = current.bounds
            cap = spec.size.max_width * (1+config.max_width_excess)
            width_axis = spec.size.width_axis
            if (width_axis is (RoomWidthAxis.X if normal == 0 else RoomWidthAxis.Y)
                    or (width_axis is RoomWidthAxis.ANY and cb[axis+2]-cb[axis] > cap)):
                limit = min(limit, cap-(cb[normal+2]-cb[normal]))
        depth = floor(limit/grid + tolerance)*grid
        # One small local adjustment for shape constraints that the bounds
        # cannot predict. No combinatorial backtracking or arbitrary depth scan.
        shallow = floor(min(limit, config.micro_repair_max_depth)/grid + tolerance)*grid
        for d in dict.fromkeys((depth, shallow)):
            if d <= tolerance or d + tolerance < minimum:
                continue
            low, high = sorted((position, position+sign*d))
            patch = box(left, low, right, high) if axis == 0 else box(low, left, high, right)
            if target_buffer.covers(patch) and all(
                    abs(v/grid-round(v/grid)) <= tolerance for v in patch.bounds):
                yield patch


class WallExtensionProcessor(FloorPlanProcessor):
    processor_id = "wall_extension"
    description = "Repair footprint defects by greedy, target-driven directional expansion."
    config_type = WallExtensionConfig

    def is_applicable(self, floor_plan, context, config):
        config = cast(WallExtensionConfig, config)
        if config.transformation_version in floor_plan.applied_transformations:
            return False, "this transformation version was already applied"
        if context.specification is None:
            return False, "room specification is required for safe repair"
        if any(not is_rectilinear(tuple((p.x, p.y) for p in r.boundary.points),
                                  context.numeric.tolerance)
               for r in floor_plan.rooms if r.role is RoomRole.STANDARD):
            return False, "repair requires rectilinear rooms"
        return True, "applicable"

    def process(self, floor_plan, context, config):
        config = cast(WallExtensionConfig, config)
        tolerance, grid = context.numeric.tolerance, context.numeric.grid_size
        rooms = sorted((r for r in floor_plan.rooms if r.role is RoomRole.STANDARD),
                       key=lambda r: str(r.id))
        shapes = {r.id: to_shapely(r.boundary) for r in rooms}
        originals = dict(shapes)
        allowed = to_shapely(floor_plan.boundary).buffer(tolerance)
        rules = {rule.room_type: rule for rule in config.rules}
        specs = {item.id: item for item in context.specification.rooms}
        original_geometry = {}
        old_contacts = {}
        failed_local_targets = {}
        debug = context.mode is ExecutionMode.DEBUG
        diagnostics, rejected, affected = [], Counter(), set()
        evaluated = transactions = rounds = rounds_exhausted = 0
        transaction_retries = failed_targets_skipped = early_pocket_rejections = 0
        footprint_evaluations = 1
        termination = "iteration limit"
        budget = config.max_candidate_evaluations

        def record(kind, room_id=None, shape=None, detail="", *, walls=(), **metrics):
            if debug:
                diagnostics.append(RepairDiagnostic(
                    kind, room_id, shape.bounds if shape is not None else None, detail,
                    tuple(shape.exterior.coords) if isinstance(shape, Polygon) else (),
                    shared_walls=walls, metrics=metrics))

        def flexibility(room, state):
            return room_flexibility(state[room.id], originals[room.id],
                                    specs.get(room.id), rules.get(room.room_type), config)

        def snapshot(phase, analysis):
            if not debug:
                return
            for room in rooms:
                record("room_flexibility", room.id, shapes[room.id], phase=phase,
                       **flexibility(room, shapes))
            for category, targets in zip(("pocket", "recess", "exterior_step", "optional_recess"),
                                          (*analysis.required, analysis.optional), strict=True):
                for target in targets:
                    shared = [(r.id, line) for r in rooms
                              for line in lines(shared_boundary(shapes[r.id], target))
                              if line.length > tolerance]
                    diagnostics.append(RepairDiagnostic(
                        "problem" if phase == "before" else "remaining_problem",
                        bounds=target.bounds, detail=category,
                        geometry=tuple(target.exterior.coords),
                        associated_room_ids=tuple(dict.fromkeys(rid for rid, _ in shared)),
                        shared_walls=tuple((rid, tuple(line.coords)) for rid, line in shared),
                        metrics={"phase": phase, "area": target.area,
                                 "required": category != "optional_recess"}))

        def reject(room_id, patch, reason, iteration, **metrics):
            rejected[reason] += 1
            record("rejected", room_id, patch, reason, iteration=iteration, **metrics)

        def target_order(target):
            x0, y0, x1, y1 = target.bounds
            return (min(x1-x0, y1-y0) > config.micro_repair_max_depth+tolerance,
                    -target.area, target.bounds)

        def construct(category, target, iteration, round_end, attempted_starts):
            nonlocal evaluated
            trial = dict(shapes)
            remaining = target
            options = []
            # Preserve the existing two-participant transaction bound; one
            # purposeful patch per room in a transaction, no backtracking.
            for _ in range(2):
                participants = []
                parts = _rectangular_sections(remaining, tolerance)
                used = {o[0].id for o in options}
                for room in rooms:
                    if room.id in used or room.id not in specs or room.room_type not in rules:
                        continue
                    info = flexibility(room, trial)
                    if float(info["area_headroom"]) <= tolerance:
                        continue
                    if room.id not in original_geometry:
                        original_geometry[room.id] = _original_geometry(originals[room.id])
                    rule = rules[room.room_type]
                    for part in parts:
                        for contact in _contact_walls(trial[room.id], original_geometry[room.id][2],
                                                      part, rule.max_distance, tolerance):
                            participants.append((room, part, contact, info))
                participants.sort(key=lambda e: (not e[2].full(tolerance),
                    -float(e[3]["score"]), -e[2].width, str(e[0].id),
                    e[2].axis, e[2].position, e[2].lo, e[1].bounds))
                selected = None
                for room, part, contact, info in participants:
                    # Retry from the next distinct starting wall. Earlier local
                    # failures and the previous chosen start need not be repeated.
                    # A previous start may still participate as the second room.
                    if not options:
                        start = (room.id, part.wkb, contact)
                        if start in attempted_starts:
                            continue
                        attempted_starts.add(start)
                    rule, spec = rules[room.room_type], specs[room.id]
                    current = trial[room.id]
                    for patch in _directional_patches(contact, current, originals[room.id], part,
                            spec, rule, info, config, grid, tolerance, pocket=category == 0):
                        if evaluated >= round_end:
                            return options, trial
                        evaluated += 1
                        if (patch.area > float(info["area_headroom"])+tolerance
                                or not allowed.covers(patch)
                                or any(patch.intersection(other).area > tolerance for other in trial.values())):
                            reject(room.id, patch, "boundary, overlap or area capacity", iteration)
                            continue
                        candidate = unary_union((current, patch)).simplify(0)
                        if (not isinstance(candidate, Polygon) or not candidate.is_valid
                                or candidate.interiors or not is_rectilinear(
                                    tuple(candidate.exterior.coords)[:-1], tolerance)):
                            reject(room.id, patch, "invalid room polygon", iteration)
                            continue
                        reason, quality, metrics = extension_quality(
                            originals[room.id], candidate, room.room_type, rule, config, tolerance,
                            original_geometry=original_geometry[room.id])
                        if reason:
                            reject(room.id, patch, reason, iteration)
                            continue
                        proposed = dict(trial)
                        proposed[room.id] = candidate
                        reason = candidate_protection(
                            floor_plan, context, shapes, proposed, room.id,
                            area_excess=config.max_area_excess, width_excess=config.max_width_excess,
                            allow_corridor_expansion=True, old_contacts=old_contacts)
                        if reason:
                            reject(room.id, patch, reason, iteration)
                            continue
                        local = expansion_flexibility(current, patch, info, config, tolerance)
                        score = 0.8*quality + 0.2*float(local["expansion_flexibility"])
                        selected = (room, patch, candidate, score,
                                    dict(metrics, **local, wall_score=score,
                                         full_wall_available=contact.full(tolerance)))
                        trial = proposed
                        break
                    if selected is not None:
                        break
                if selected is None:
                    break
                options.append(selected)
                remaining = remaining.difference(selected[1])
                if remaining.area <= tolerance:
                    break
            return options, trial

        analysis = _analyze_footprint(occupied_footprint(shapes.values()), config, tolerance)
        snapshot("before", analysis)
        for iteration in range(config.max_iterations):
            required_targets = [(c, t) for c, group in enumerate(analysis.required)
                                for t in sorted(group, key=target_order)]
            optional_targets = [(3, t) for t in sorted(analysis.optional, key=target_order)
                                if config.repair_optional_recesses]
            targets = required_targets + optional_targets
            if not targets:
                termination = "no remaining required targets" if analysis.optional else "no remaining problems"
                break
            if evaluated >= budget:
                termination = "candidate budget exhausted"
                break
            rounds += 1
            round_end = min(budget, evaluated+config.max_round_candidate_evaluations)
            committed = False
            for category, target in targets:
                if evaluated >= round_end:
                    break
                target_key = (category, target.normalize().wkb)
                if target_key in failed_local_targets and failed_local_targets[target_key] == (
                        _local_target_state(target, shapes, tolerance)):
                    failed_targets_skipped += 1
                    continue
                attempted_starts = set()
                local_only = True
                # At most three greedy transactions for a required target,
                # one for an optional target. Never combine alternative trees.
                for attempt in range(3 if category < 3 else 1):
                    if evaluated >= round_end:
                        break
                    options, trial = construct(category, target, iteration, round_end, attempted_starts)
                    if not options:
                        break
                    transactions += 1
                    if attempt:
                        transaction_retries += 1
                    # Recheck all changed rooms together before the expensive
                    # footprint analysis. No partial geometry has been committed.
                    reason = None
                    for room, *_ in options:
                        reason = candidate_protection(
                            floor_plan, context, shapes, trial, room.id,
                            area_excess=config.max_area_excess, width_excess=config.max_width_excess,
                            allow_corridor_expansion=True, old_contacts=old_contacts)
                        if reason:
                            break
                    if not reason and category == 0 and _pocket_remains_required(
                            target, trial.values(), config, tolerance):
                        reason = "required pocket remains (early check)"
                        early_pocket_rejections += 1
                    if not reason:
                        # A global rejection can change after a distant repair:
                        # do not memoize it as a purely local failure.
                        local_only = False
                        after = _analyze_footprint(occupied_footprint(trial.values()), config, tolerance)
                        footprint_evaluations += 1
                        reason = _repair_rejection(analysis, after, target, category, tolerance)
                    if reason:
                        reject(options[0][0].id, options[0][1], reason, iteration,
                               transaction=transactions, attempt=attempt+1)
                        continue
                    # Commit the first valid greedy transaction.
                    for room, patch, candidate, score, metrics in options:
                        walls = tuple((room.id, tuple(line.coords)) for line in
                                      lines(shared_boundary(shapes[room.id], patch)))
                        trace = dict(iteration=iteration, score=score, transaction=transactions,
                                     attempt=attempt+1, walls=walls, room_count=len(options),
                                     required=category < 3, **metrics)
                        record("candidate", room.id, patch, "valid directional repair", **trace)
                        room.boundary = from_shapely(candidate, tolerance)
                        shapes[room.id] = candidate
                        affected.add(room.id)
                        record("accepted", room.id, patch, "applied directional repair", **trace)
                    analysis = after
                    old_contacts.clear()
                    committed = True
                    break
                if committed:
                    break
                # Incomplete searches caused by a budget limit are not failures
                # we can safely reuse in a later round.
                if local_only and evaluated < round_end:
                    failed_local_targets[target_key] = _local_target_state(target, shapes, tolerance)
                else:
                    failed_local_targets.pop(target_key, None)
            if evaluated >= round_end:
                rounds_exhausted += 1
            if not committed:
                termination = ("candidate budget exhausted" if evaluated >= budget else
                               "round candidate budget exhausted" if evaluated >= round_end else
                               "no beneficial directional repair")
                break

        required_remaining = sum(len(group) for group in analysis.required)
        optional_remaining = len(analysis.optional)
        if not required_remaining and (not config.repair_optional_recesses or not optional_remaining):
            termination = "no remaining required targets" if optional_remaining else "no remaining problems"
        snapshot("after", analysis)
        floor_plan.applied_transformations.add(config.transformation_version)
        return ProcessorOutcome(
            ProcessorStatus.CHANGED if affected else ProcessorStatus.NO_CHANGE,
            "repaired footprint" if affected else "no beneficial repair found",
            tuple(sorted(affected, key=str)),
            metrics={"rooms_modified": len(affected), "candidates_evaluated": evaluated,
                     "candidate_budget": budget, "round_candidate_budget": config.max_round_candidate_evaluations,
                     "repair_rounds": rounds, "rounds_budget_exhausted": rounds_exhausted,
                     "transactions_attempted": transactions, "footprint_evaluations": footprint_evaluations,
                     "transaction_retries": transaction_retries,
                     "failed_targets_skipped": failed_targets_skipped,
                     "early_pocket_rejections": early_pocket_rejections,
                     "termination": termination, "remaining_problems": required_remaining,
                     "remaining_required": required_remaining, "remaining_optional": optional_remaining,
                     **{"rejected: " + key: count for key, count in sorted(rejected.items())}},
            diagnostics=tuple(diagnostics))
