"""Cumulative extension checks relative to the solved room's original walls."""
from __future__ import annotations

from shapely.geometry import LineString, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from ...domain import RoomType
from ...geometry_analysis import lines, measure_room_shape


def room_flexibility(shape, original, spec, rule, config):
    """Area headroom and room-type preference, independent of wall direction."""
    if rule is None or spec is None:
        return {"score": 0.0, "eligible": False, "area": shape.area,
                "reason": "room type disabled" if rule is None else "missing specification"}
    size = spec.size
    if rule.room_type is RoomType.HALLWAY:
        # Circulation can grow beyond the ordinary room percentage cap.
        x0, y0, x1, y1 = original.bounds
        width = min(x1 - x0, y1 - y0)
        growth = config.max_extensions_per_room * max(
            width * rule.max_distance,
            config.hallway_max_widening_width * config.hallway_max_widening_depth,
        )
    else:
        growth = original.area * config.max_relative_area_growth
    headroom = growth - (shape.area - original.area)
    if size.max_area > 0:
        headroom = min(headroom, size.max_area * (1 + config.max_area_excess) - shape.area)
    headroom = max(0.0, headroom)
    ideal = (size.min_area + size.max_area) / 2 if size.max_area > 0 else size.min_area
    capacity = min(1.0, headroom / max(growth, 1e-9))
    need = max(0.0, min(1.0, (ideal - shape.area) / max(ideal, 1e-9)))
    bounds = shape.bounds
    return {"score": round(rule.flexibility * (0.75 * capacity + 0.25 * need), 4) if headroom else 0.0,
            "eligible": headroom > 0, "area": shape.area, "ideal_area": ideal,
            "area_headroom": headroom, "max_distance": rule.max_distance,
            "aspect_ratio": (bounds[2] - bounds[0]) / (bounds[3] - bounds[1]),
            "type_flexibility": rule.flexibility}


def expansion_flexibility(current, patch, info, config, tolerance):
    """Measure the impact of this particular rectangular addition.

    Room-level flexibility remains a general preference, not an eligibility
    threshold. A micro-repair is a shallow addition on a real contact wall,
    small relative to the receiving room. It does not relax any hard rule.
    """
    x0, y0, x1, y1 = patch.bounds
    width, height = x1 - x0, y1 - y0
    faces = (
        (LineString(((x0, y0), (x1, y0))), width, height),
        (LineString(((x0, y1), (x1, y1))), width, height),
        (LineString(((x0, y0), (x0, y1))), height, width),
        (LineString(((x1, y0), (x1, y1))), height, width),
    )
    contacts = [
        (depth, -attachment) for face, attachment, depth in faces
        if attachment > tolerance
        and face.intersection(current.boundary).length + tolerance >= attachment
    ]
    if not contacts:
        return {"expansion_flexibility": 0.0, "micro_repair": False}
    depth, negative_width = min(contacts)
    attachment = -negative_width
    relative_area = patch.area / max(current.area, tolerance)
    headroom = float(info["area_headroom"])
    general = float(info["score"])
    capacity_used = min(1.0, patch.area / max(headroom, tolerance))
    micro = (
        depth <= config.micro_repair_max_depth + tolerance
        and relative_area <= config.micro_repair_max_relative_area + tolerance
        and depth <= attachment * config.max_partial_depth_to_width + tolerance
    )
    if micro:
        # Small dimensional corrections are primarily judged by their impact;
        # a naturally low-flexibility room can still be a good recipient.
        score = 0.10 * general + 0.70 * (1 - min(1.0, relative_area)) + 0.20 * (1 - capacity_used)
    else:
        # Preserve room-type preference for substantial extensions, while
        # discounting candidates that consume most of the available headroom.
        score = general * (1 - 0.50 * capacity_used)
    return {
        "expansion_flexibility": round(score, 4),
        "micro_repair": micro,
        "room_flexibility": general,
        "attachment_width": attachment,
        "expansion_depth": depth,
        "relative_patch_area": relative_area,
        "area_capacity_used": capacity_used,
    }


def _original_geometry(original):
    """Measurements and wall geometry invariant for one post-processing call."""
    original = original.simplify(0)
    points = list(orient(original, sign=1.0).exterior.coords)
    walls = tuple((a, b, LineString((a, b)))
                  for a, b in zip(points, points[1:], strict=False))
    return (original, measure_room_shape(original), walls,
            original.symmetric_difference(box(*original.bounds)).area)


def extension_quality(original, candidate, room_type, rule, config, tolerance, *,
                      original_geometry=None):
    """Count geometrically distinct strips on original walls, not iterations.

    Reject fragmented and unanchored shapes. A filled corner between two full
    wall strips is allowed if the final room is rectangular.
    """
    if original_geometry is None:
        original_geometry = _original_geometry(original)
    original, old, walls, rectangle_difference = original_geometry
    candidate = candidate.simplify(0)
    added = candidate.difference(original)
    if added.area <= tolerance:
        return "no added area", 0.0, {}
    growth = added.area / original.area
    hallway = room_type is RoomType.HALLWAY
    if not hallway and growth > config.max_relative_area_growth + tolerance:
        return "cumulative room area growth", 0.0, {"area_growth": growth}
    corridor_width = min(old.width, old.height)
    if hallway and rectangle_difference > tolerance:
        return "hallway requires a rectangular original corridor", 0.0, {}
    minimum_width = max(corridor_width, config.hallway_min_extension_width) if hallway else config.min_extension_width
    minimum_depth = config.hallway_min_extension_depth if hallway else config.min_extension_depth
    new = measure_room_shape(candidate)
    residual = min(config.min_residual_edge, minimum_depth) if hallway else config.min_residual_edge
    if sum(v < residual - tolerance for v in new.edge_lengths) > sum(v < residual - tolerance for v in old.edge_lengths):
        return "short residual wall", 0.0, {}
    old_sections = old.horizontal_widths + old.vertical_widths
    new_sections = new.horizontal_widths + new.vertical_widths
    if old_sections and new_sections and min(new_sections) + tolerance < min(minimum_width, min(old_sections)):
        return "narrow room section", 0.0, {}

    strips = []
    central_count = full_count = 0
    max_depth = 0.0
    penalties = []
    for a, b, wall in walls:
        horizontal = abs(a[1] - b[1]) <= tolerance
        axis = 0 if horizontal else 1
        normal = 1 - axis
        intervals = sorted((min(p[axis] for p in line.coords), max(p[axis] for p in line.coords))
                           for line in lines(wall.intersection(added.boundary)) if line.length > tolerance)
        merged = []
        for lo, hi in intervals:
            if merged and lo <= merged[-1][1] + tolerance:
                merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
            else:
                merged.append((lo, hi))
        if len(merged) > 1:
            return "separated extensions on one wall", 0.0, {}
        wall_lo, wall_hi = sorted((a[axis], b[axis]))
        face = a[normal]
        sign = (-1 if b[0] > a[0] else 1) if horizontal else (1 if b[1] > a[1] else -1)
        far = candidate.bounds[normal + 2] if sign > 0 else candidate.bounds[normal]
        for lo, hi in merged:
            low, high = sorted((face, far))
            region = box(lo, low, hi, high) if horizontal else box(low, lo, high, hi)
            strip = added.intersection(region)
            if strip.area <= tolerance:
                continue
            width = hi - lo
            depth = strip.bounds[normal + 2] - strip.bounds[normal]
            if strip.symmetric_difference(box(*strip.bounds)).area > tolerance:
                return "stepped or fragmented extension", 0.0, {}
            if depth > rule.max_distance + tolerance:
                return "cumulative extension distance", 0.0, {"depth": depth}
            max_depth = max(max_depth, depth)
            full = lo <= wall_lo + tolerance and hi >= wall_hi - tolerance
            central = not full and lo > wall_lo + tolerance and hi < wall_hi - tolerance
            if hallway:
                if width + tolerance < minimum_width or depth + tolerance < minimum_depth:
                    return "hallway extension dimensions", 0.0, {}
                if abs(width - corridor_width) <= tolerance:
                    # A same-width end extension or branch is a corridor.
                    penalties.append(0.1 if central else 0.0)
                else:
                    if (width > config.hallway_max_widening_width + tolerance
                            or depth > config.hallway_max_widening_depth + tolerance):
                        return "hallway widening limit", 0.0, {"width": width, "depth": depth}
                    penalties.append(0.35 + 0.25 * min(1.0, depth / width))
            elif not full:
                if width + tolerance < minimum_width or depth + tolerance < minimum_depth:
                    return "partial extension dimensions", 0.0, {}
                if (depth > minimum_width + tolerance
                        and width / wall.length + tolerance < config.min_partial_wall_coverage):
                    return "insufficient original wall coverage", 0.0, {}
                if depth / width > config.max_partial_depth_to_width + tolerance:
                    return "deep narrow extension", 0.0, {}
                if central:
                    normal_depth = old.height if horizontal else old.width
                    if depth / normal_depth > config.max_central_depth_fraction + tolerance:
                        return "deep central extension", 0.0, {}
                penalties.append((0.5 if central else 0.2) + min(1.0, depth / width) * 0.25)
            if full:
                full_count += 1
            if central:
                central_count += 1
            strips.append(strip)
    count = len(strips)
    metrics = {"extension_count": count, "area_growth": growth, "max_depth": max_depth,
               "central_extensions": central_count, "full_wall_extensions": full_count}
    if not count or count > config.max_extensions_per_room:
        return "extension count limit", 0.0, metrics
    if central_count > 1 and not hallway:
        return "multiple central protrusions", 0.0, metrics
    remainder = added.difference(unary_union(strips))
    if remainder.area > tolerance:
        if full_count != count or count < 2 or candidate.symmetric_difference(box(*candidate.bounds)).area > tolerance:
            return "extension not supported by original wall", 0.0, metrics
    if new.concave_corners > old.concave_corners + 2 * config.max_extensions_per_room:
        return "room shape complexity", 0.0, metrics
    old_ratio = max(old.width / old.height, old.height / old.width)
    new_ratio = max(new.width / new.height, new.height / new.width)
    ratio_penalty = 0.0 if hallway else min(1.0, max(0.0, new_ratio / old_ratio - 1.0))
    shape_penalty = min(1.0, sum(penalties) / max(1, count))
    growth_penalty = 0.0 if hallway else growth
    quality = max(0.0, 1.0 - 0.40 * shape_penalty - 0.30 * ratio_penalty - 0.30 * growth_penalty)
    metrics["shape_score"] = quality
    return None, quality, metrics
