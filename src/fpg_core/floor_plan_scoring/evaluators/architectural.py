"""Architectural quality policies, independent of generation and repair.

The existing scoring profile remains unchanged. A consumer can opt in to these
evaluators with its own configuration. All lengths are in project units.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import ceil, floor, sqrt
from statistics import mean
from typing import Any

from shapely.geometry import LineString, box
from shapely.ops import unary_union

from ...domain import RoomType
from ...geometry_analysis import detect_recesses, exterior_profile, polygons
from ...geometry_analysis.exterior_profile import ExteriorWallStep
from ..context import ScoringContext
from ..exceptions import ScoringConfigurationError
from ..types import (
    EvaluationStatus,
    EvaluatorKey,
    EvaluatorResult,
    FindingSeverity,
    ScoreFinding,
    ScoreMetric,
)
from .base import FloorPlanEvaluator
from .common import clamp_score, require_non_negative, require_positive, typed_settings
from .floor_traffic_quality import (
    FloorTrafficQualityEvaluator,
    FloorTrafficQualitySettings,
)
from .private_zone_quality import (
    PRIVATE_ZONE_QUALITY_KEY,
    PrivateZoneQualitySettings,
    _private_trips,
)
from .room_relationship_quality import (
    RoomRelationshipQualityEvaluator,
    RoomRelationshipQualitySettings,
)
from .room_size_consistency import (
    RoomSizeConsistencyEvaluator,
    RoomSizeConsistencySettings,
)

EXTERIOR_SHAPE_QUALITY_KEY = EvaluatorKey("exterior_shape_quality")
ROOM_SIZE_QUALITY_KEY = EvaluatorKey("room_size_quality")
ARCHITECTURAL_RELATIONSHIP_KEY = EvaluatorKey("architectural_room_relationship_quality")
ARCHITECTURAL_TRAFFIC_KEY = EvaluatorKey("architectural_floor_traffic_quality")
LIVING_SPACE_QUALITY_KEY = EvaluatorKey("living_space_quality")

PRIVATE_TYPES = frozenset((RoomType.BEDROOM, RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM))


def _weighted(parts: list[tuple[float, float]]) -> float:
    active = [(score, weight) for score, weight in parts if weight > 0]
    if not active:
        return 100.0
    scale = max(weight for _, weight in active)
    return clamp_score(sum(score * (weight / scale) for score, weight in active)
                       / sum(weight / scale for _, weight in active))


def _weights(*weights: float) -> None:
    for weight in weights:
        require_non_negative(weight, "Quality weight")
    if not any(weights):
        raise ScoringConfigurationError("At least one quality weight must be positive.")


def _falloff(value: float, preferred: float, zero: float) -> float:
    return clamp_score(100 * (1 - max(0.0, value - preferred) / (zero - preferred)))


def _finding(code: str, message: str, *ids: str) -> ScoreFinding:
    return ScoreFinding(code, message, FindingSeverity.WARNING, tuple(ids))


def _result(key, context, score, findings, metrics, payload):
    return EvaluatorResult(
        key, EvaluationStatus.COMPLETED, clamp_score(score), tuple(findings),
        tuple(metrics), payload if context.include_details else None,
    )


def _not_applicable(key):
    return EvaluatorResult(key, EvaluationStatus.NOT_APPLICABLE, None)


@dataclass(frozen=True, slots=True)
class ExteriorShapeQualitySettings:
    preferred_recess_ratio: float = 1.0
    short_wall_length: float = 10.0
    significant_step: float = 1.0
    local_turn_allowance: int = 2
    preferred_excess_turns: float = 4.0
    zero_excess_turns: float = 18.0
    reference_span: float = 100.0
    preferred_perimeter_ratio: float = 1.2
    zero_perimeter_ratio: float = 1.8
    recess_weight: float = 35.0
    local_weight: float = 30.0
    overall_weight: float = 20.0
    perimeter_weight: float = 15.0

    def __post_init__(self) -> None:
        for value in (self.preferred_recess_ratio, self.short_wall_length,
                      self.significant_step, self.reference_span):
            require_positive(value, "Exterior shape dimension or ratio")
        require_non_negative(self.preferred_excess_turns, "Preferred excess turns")
        require_positive(self.zero_excess_turns, "Zero-score excess turns")
        require_positive(self.preferred_perimeter_ratio, "Preferred perimeter ratio")
        require_positive(self.zero_perimeter_ratio, "Zero-score perimeter ratio")
        if (type(self.local_turn_allowance) is not int or self.local_turn_allowance < 1
                or self.zero_excess_turns <= self.preferred_excess_turns
                or self.significant_step > self.short_wall_length
                or not 1 <= self.preferred_perimeter_ratio < self.zero_perimeter_ratio):
            raise ScoringConfigurationError("Invalid exterior shape thresholds.")
        _weights(self.recess_weight, self.local_weight, self.overall_weight, self.perimeter_weight)


class ExteriorShapeQualityEvaluator(FloorPlanEvaluator):
    key = EXTERIOR_SHAPE_QUALITY_KEY
    settings_type = ExteriorShapeQualitySettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        cfg = typed_settings(settings, self.settings_type, str(self.key))
        footprint = context.room_union
        if footprint is None or footprint.is_empty or not footprint.is_valid:
            return _not_applicable(self.key)
        parts = polygons(footprint)
        if not parts:
            return _not_applicable(self.key)
        details_enabled = context.include_details
        findings = []
        recesses = []
        severity_sum = 0.0
        for recess in detect_recesses(footprint, 1e-6):
            width = float(recess.entrance.length)
            if width <= 1e-6:
                continue
            ratios = [recess.depth / width]
            ratios.extend(s.depth / s.width for s in recess.sections if s.width > 1e-6)
            ratio = max(ratios)
            level = max((s.level for s in recess.sections), default=1)
            severity = max(0.0, ratio / cfg.preferred_recess_ratio - 1.0)
            severity += 0.25 * max(0, level - 1, recess.branch_count - 1)
            # Microscopic indentations do not get the same weight as deep bays.
            severity *= min(1.0, recess.depth / cfg.short_wall_length)
            severity_sum += severity
            if details_enabled:
                recesses.append({
                    "rings": [list(p.exterior.coords) for p in polygons(recess.polygon)],
                    "entrance": list(recess.entrance.coords), "width": width,
                    "depth": recess.depth, "ratio": ratio, "severity": severity,
                    "level": level, "branches": recess.branch_count,
                })
        recess_score = clamp_score(100 / (1 + severity_sum))
        if severity_sum > 0:
            findings.append(_finding("EXTERIOR_RECESS_SEVERITY",
                                     "Deep, narrow or nested exterior recesses reduce shape quality."))

        clusters = []
        local_excess = 0
        seen_steps: set[tuple[tuple[float, float], ...]] = set()
        for direction in ("front", "back", "left", "right"):
            group: list[ExteriorWallStep] = []
            groups = []
            for step in exterior_profile(footprint, direction).steps:
                if step.depth < cfg.significant_step:
                    continue
                # Do not bridge gaps or unrelated walls in the directional silhouette.
                if group and (step.location - group[-1].location > cfg.short_wall_length
                              or group[-1].after.end != step.before.end
                              or group[-1].after.position != step.before.position):
                    groups.append(group)
                    group = []
                group.append(step)
            if group:
                groups.append(group)
            for group in groups:
                excess = max(0, len(group) - cfg.local_turn_allowance)
                if not excess:
                    continue
                keys = {tuple(sorted(tuple(p) for p in step.geometry.coords)) for step in group}
                new = keys - seen_steps
                seen_steps.update(keys)
                local_excess += min(excess, len(new))
                if details_enabled:
                    clusters.append({
                        "direction": direction, "step_count": len(group),
                        "excess": excess,
                        "steps": [list(step.geometry.coords) for step in group],
                        "short_walls": [list(step.after.geometry.coords) for step in group[:-1]],
                    })
        local_score = clamp_score(100 / (1 + local_excess / cfg.local_turn_allowance))
        if local_excess:
            findings.append(_finding("EXTERIOR_LOCAL_COMPLEXITY",
                                     "Closely spaced exterior wall steps create a busy silhouette."))

        # Exact collinear vertices are not architectural turns. Very short edges
        # are still inspected locally, but do not inflate the global turn count.
        turn_count = 0
        for part in parts:
            coords = list(part.exterior.simplify(0).coords)[:-1]
            for i, vertex in enumerate(coords):
                a, b = coords[i - 1], coords[(i + 1) % len(coords)]
                incoming = (vertex[0] - a[0], vertex[1] - a[1])
                outgoing = (b[0] - vertex[0], b[1] - vertex[1])
                if (abs(incoming[0] * outgoing[1] - incoming[1] * outgoing[0]) > 1e-9
                        and max(abs(incoming[0]), abs(incoming[1])) >= cfg.significant_step
                        and max(abs(outgoing[0]), abs(outgoing[1])) >= cfg.significant_step):
                    turn_count += 1
        span = sqrt(float(footprint.area))
        excess_turns = max(0, turn_count - 4) / max(1.0, span / cfg.reference_span)
        overall_score = _falloff(excess_turns, cfg.preferred_excess_turns, cfg.zero_excess_turns)
        if overall_score < 100:
            findings.append(_finding("EXTERIOR_OVERALL_COMPLEXITY",
                                     "The number of significant exterior turns is high for this footprint."))

        minx, miny, maxx, maxy = footprint.bounds
        width, height = maxx - minx, maxy - miny
        # Compare to an equal-area rectangle with the footprint bounding aspect,
        # not a square, so an ordinary elongated rectangular house is not penalized.
        reference = 2 * (width + height) * sqrt(footprint.area / (width * height))
        perimeter = sum(float(p.exterior.length) for p in parts)
        perimeter_ratio = perimeter / reference
        perimeter_score = _falloff(perimeter_ratio, cfg.preferred_perimeter_ratio,
                                   cfg.zero_perimeter_ratio)
        if perimeter_score < 100:
            findings.append(_finding("EXTERIOR_PERIMETER_EXCESS",
                                     "Exterior wall length is high relative to occupied area."))

        scores = [
            ("Recess severity", recess_score, cfg.recess_weight),
            ("Local complexity", local_score, cfg.local_weight),
            ("Overall complexity", overall_score, cfg.overall_weight),
            ("Perimeter efficiency", perimeter_score, cfg.perimeter_weight),
        ]
        metrics = [ScoreMetric(name.lower().replace(" ", "_") + "_score", score)
                   for name, score, _ in scores]
        metrics.extend((ScoreMetric("recess_severity", severity_sum),
                        ScoreMetric("local_excess_steps", local_excess),
                        ScoreMetric("exterior_turn_count", turn_count),
                        ScoreMetric("normalized_excess_turns", excess_turns),
                        ScoreMetric("perimeter_ratio", perimeter_ratio)))
        return _result(self.key, context, _weighted([(s, w) for _, s, w in scores]),
                       findings, metrics, {"recesses": recesses, "clusters": clusters,
                                           "components": scores})


@dataclass(frozen=True, slots=True)
class RoomSizeQualitySettings:
    relative: RoomSizeConsistencySettings
    area_weight: float = 40.0
    relative_weight: float = 60.0

    def __post_init__(self) -> None:
        if not isinstance(self.relative, RoomSizeConsistencySettings):
            raise ScoringConfigurationError("Room size quality requires relative size rules.")
        _weights(self.area_weight, self.relative_weight)


class RoomSizeQualityEvaluator(FloorPlanEvaluator):
    key = ROOM_SIZE_QUALITY_KEY
    settings_type = RoomSizeQualitySettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        cfg = typed_settings(settings, self.settings_type, str(self.key))
        if not context.rooms:
            return _not_applicable(self.key)
        relative = RoomSizeConsistencyEvaluator().evaluate(context, cfg.relative)
        rows: list[dict[str, Any]] = []
        findings = list(relative.findings)
        merged = set(context.identity_redirects.values())
        for room in context.rooms:
            # A merged corridor is a union of several specifications, not one
            # original room. Do not compare its area to an unrelated single limit.
            if room.room_id in merged and room.room_type is RoomType.HALLWAY:
                continue
            spec = context.specs_by_id[room.room_id].size
            if room.area <= 0:
                score = 0.0
            elif room.area < spec.min_area:
                score = 100 * room.area / spec.min_area
            elif room.area > spec.max_area:
                score = 100 * spec.max_area / room.area
            else:
                score = 100.0
            if score < 100:
                findings.append(_finding("ROOM_AREA_OUTSIDE_RANGE",
                                         f"{room.name} is outside its specified area range.", room.room_id))
            rows.append({"room_id": room.room_id, "name": room.name, "area": room.area,
                         "minimum": spec.min_area, "maximum": spec.max_area, "score": score})
        parts = []
        metrics = list(relative.metrics)
        if rows:
            area_score = mean(row["score"] for row in rows)
            parts.append((area_score, cfg.area_weight))
            metrics.append(ScoreMetric("area_compliance_score", area_score))
        if relative.score is not None:
            parts.append((relative.score, cfg.relative_weight))
            metrics.append(ScoreMetric("relative_size_score", relative.score))
        if not any(weight > 0 for _, weight in parts):
            return _not_applicable(self.key)
        payload = relative.visualization_payload if isinstance(relative.visualization_payload, dict) else {}
        return _result(self.key, context, _weighted(parts), findings, metrics,
                       {"areas": rows, "rules": payload.get("rules", [])})


@dataclass(frozen=True, slots=True)
class ArchitecturalRelationshipSettings:
    relationships: RoomRelationshipQualitySettings
    reference_span: float = 100.0
    minimum_scale: float = 0.8
    maximum_scale: float = 1.6

    def __post_init__(self) -> None:
        if not isinstance(self.relationships, RoomRelationshipQualitySettings):
            raise ScoringConfigurationError("Expected room relationship rules.")
        for value in (self.reference_span, self.minimum_scale, self.maximum_scale):
            require_positive(value, "Relationship scale")
        if self.minimum_scale > self.maximum_scale:
            raise ScoringConfigurationError("Relationship scale limits are reversed.")


class ArchitecturalRelationshipEvaluator(FloorPlanEvaluator):
    key = ARCHITECTURAL_RELATIONSHIP_KEY
    settings_type = ArchitecturalRelationshipSettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        cfg = typed_settings(settings, self.settings_type, str(self.key))
        span = sqrt(sum(room.area for room in context.rooms
                        if room.room_type not in (RoomType.GARAGE, RoomType.VERANDA)))
        scale = min(cfg.maximum_scale, max(cfg.minimum_scale, span / cfg.reference_span))
        rules = cfg.relationships

        def scaled(rule):
            return replace(rule, preferred_maximum_distance=rule.preferred_maximum_distance * scale,
                           zero_score_distance=rule.zero_score_distance * scale)

        result = RoomRelationshipQualityEvaluator().evaluate(context, replace(
            rules, proximity_rules=tuple(scaled(r) for r in rules.proximity_rules),
            clustering_rules=tuple(scaled(r) for r in rules.clustering_rules),
        ))
        return replace(result, evaluator_key=self.key,
                       metrics=(*result.metrics, ScoreMetric("distance_scale", scale)))


@dataclass(frozen=True, slots=True)
class ArchitecturalTrafficSettings:
    routes: FloorTrafficQualitySettings
    route_weight: float = 70.0
    interference_weight: float = 30.0
    private_coverage_zero_ratio: float = 0.30
    heatmap_cell_size: float = 2.0
    complete_bedroom_routes: bool = False
    hallway_utilization_weight: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.routes, FloorTrafficQualitySettings):
            raise ScoringConfigurationError("Expected walking route settings.")
        _weights(self.route_weight, self.interference_weight, self.hallway_utilization_weight)
        if type(self.complete_bedroom_routes) is not bool:
            raise ScoringConfigurationError("complete_bedroom_routes must be a boolean.")
        require_positive(self.private_coverage_zero_ratio, "Private transit coverage")
        require_positive(self.heatmap_cell_size, "Traffic heatmap cell size")
        if self.private_coverage_zero_ratio > 1:
            raise ScoringConfigurationError("Private transit coverage ratio must not exceed 1.")


def _coverage_heatmap(footprints, occupied, cell_size):
    # Sparse per-route coverage, derived from exactly the same buffered paths as
    # scoring. Bound grid resolution for large plots; no per-room grid rescans.
    if not footprints:
        return {"cell_size": cell_size, "cells": []}
    minx, miny, maxx, maxy = occupied.bounds
    cell_size = max(cell_size, sqrt((maxx - minx) * (maxy - miny) / 12000))
    totals = {}
    for footprint in footprints:
        x0, y0, x1, y1 = footprint.bounds
        for ix in range(floor(x0 / cell_size), ceil(x1 / cell_size)):
            for iy in range(floor(y0 / cell_size), ceil(y1 / cell_size)):
                cell = box(ix * cell_size, iy * cell_size,
                           (ix + 1) * cell_size, (iy + 1) * cell_size)
                area = float(footprint.intersection(cell).area)
                if area > 1e-9:
                    key = (ix, iy)
                    totals[key] = totals.get(key, 0.0) + area
    cells = []
    for (ix, iy), total in sorted(totals.items()):
        cell = box(ix * cell_size, iy * cell_size,
                   (ix + 1) * cell_size, (iy + 1) * cell_size)
        inside = float(occupied.intersection(cell).area)
        if inside > 1e-9:
            cells.append((ix * cell_size, iy * cell_size, total / inside))
    return {"cell_size": cell_size, "cells": cells}


def _hallway_utilization(context: ScoringContext, traffic_routes: list[dict]) -> tuple[float | None, list[dict]]:
    """Area-weighted use of distinct physical halls by selected, walkable trips."""
    hallways = [room for room in context.rooms if room.room_type is RoomType.HALLWAY and room.area > 0]
    if not hallways:
        return None, []
    private_routes: list[dict] = []
    config = context._scoring_config
    if config is not None:
        enabled_groups = {group.key for group in config.groups if group.enabled}
        for rule in config.evaluators:
            if (rule.key == PRIVATE_ZONE_QUALITY_KEY and rule.enabled
                    and rule.group_key in enabled_groups
                    and isinstance(rule.settings, PrivateZoneQualitySettings)):
                private_routes, _ = _private_trips(context, rule.settings)
                break

    if not traffic_routes and not private_routes:
        return None, []
    used = {room.room_id: {"traffic": 0, "privacy": 0} for room in hallways}
    for category, routes in (("traffic", traffic_routes), ("privacy", private_routes)):
        for route in routes:
            if route["distance"] is None or len(route["points"]) < 2:
                continue
            line = LineString(route["points"])
            for room in hallways:
                # Only centerline travel within the actual hall counts, not
                # a path buffer grazing it or a point touching its boundary.
                if line.intersection(room.polygon).difference(room.polygon.boundary).length > 1e-6:
                    used[room.room_id][category] += 1
    rows = [{"room_id": room.room_id, "name": room.name, "area": room.area,
             "ring": room.points, "used": any(used[room.room_id].values()),
             "traffic_trip_count": used[room.room_id]["traffic"],
             "privacy_trip_count": used[room.room_id]["privacy"]}
            for room in hallways]
    area = sum(room.area for room in hallways)
    utilized = sum(room.area for room in hallways if any(used[room.room_id].values()))
    return clamp_score(100 * utilized / area), rows


class ArchitecturalTrafficEvaluator(FloorPlanEvaluator):
    key = ARCHITECTURAL_TRAFFIC_KEY
    settings_type = ArchitecturalTrafficSettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        cfg = typed_settings(settings, self.settings_type, str(self.key))
        # Compute routes once using the common clearance-aware engine. Route
        # diagnostics are needed internally even in normal operation for interference.
        occupied = context.room_union
        if occupied is None or occupied.is_empty or not occupied.is_valid:
            return _not_applicable(self.key)
        base = FloorTrafficQualityEvaluator().evaluate(
            replace(context, include_details=True), cfg.routes,
            complete_bedroom_routes=cfg.complete_bedroom_routes,
        )
        payload = base.visualization_payload if isinstance(base.visualization_payload, dict) else {}
        routes = [route for rule in payload.get("rules", []) for route in rule["routes"]]
        utilization, halls = (
            _hallway_utilization(context, routes) if cfg.hallway_utilization_weight > 0 else (None, [])
        )
        if base.score is None and utilization is None:
            return _not_applicable(self.key)
        footprints = []
        transit: dict[str, list] = {}
        crossings = 0
        reachable = 0
        findings = list(base.findings)
        for route in routes:
            points = route["points"]
            if route["distance"] is None or len(points) < 2:
                continue
            reachable += 1
            line = LineString(points)
            footprint = line.buffer(cfg.routes.walking_clearance).intersection(occupied)
            footprints.append(footprint)
            crossed = []
            for room in context.rooms:
                if (room.room_type not in PRIVATE_TYPES
                        or room.room_id in (route["source_id"], route["destination_id"])):
                    continue
                # Centerline entry, not merely a footprint brushing a wall.
                if line.intersection(room.polygon).length <= 1e-6:
                    continue
                crossed.append(room.room_id)
                transit.setdefault(room.room_id, []).append(footprint.intersection(room.polygon))
            route["private_transit_ids"] = crossed
            if crossed:
                crossings += 1
                findings.append(_finding("PRIVATE_ROOM_THROUGH_TRAFFIC",
                                         "A trip passes through an unrelated private room.", *crossed))
        covered = unary_union(footprints)
        room_stats = []
        maximum_private_ratio = 0.0
        for room in context.rooms:
            if room.area <= 0:
                continue
            coverage = float(covered.intersection(room.polygon).area) / room.area
            intrusion = (float(unary_union(transit[room.room_id]).area) / room.area
                         if room.room_id in transit else 0.0)
            maximum_private_ratio = max(maximum_private_ratio, intrusion)
            mean_coverage = sum(float(p.intersection(room.polygon).area)
                                for p in footprints) / room.area
            room_stats.append({"room_id": room.room_id, "name": room.name,
                               "coverage_ratio": min(1.0, coverage),
                               "mean_trip_coverage": mean_coverage,
                               "private_transit_ratio": min(1.0, intrusion)})
        # Normal hallway/common-room and destination traffic are not penalized.
        # Unreachable trips contribute zero through the route component.
        crossing_ratio = crossings / reachable if reachable else 0.0
        interference = 100 * (1 - 0.5 * crossing_ratio
                              - 0.5 * min(1.0, maximum_private_ratio / cfg.private_coverage_zero_ratio))
        if not reachable:
            # No available route cannot earn a positive interference bonus.
            interference = 0.0
        metrics = [*base.metrics, ScoreMetric("interference_score", interference),
                   ScoreMetric("unreachable_trips", sum(r["distance"] is None for r in routes)),
                   ScoreMetric("private_transit_trips", crossings),
                   ScoreMetric("maximum_private_transit_ratio", maximum_private_ratio)]
        components: list[tuple[str, float, float]] = []
        if base.score is not None:
            scores = {metric.name: metric.value for metric in base.metrics}
            scale = max(cfg.routes.distance_weight, cfg.routes.detour_weight)
            dw, tw = cfg.routes.distance_weight / scale, cfg.routes.detour_weight / scale
            components.extend((
                ("Walking distance", scores["distance_score"], cfg.route_weight * dw / (dw + tw)),
                ("Detour efficiency", scores["detour_score"], cfg.route_weight * tw / (dw + tw)),
                ("Private transit interference", interference, cfg.interference_weight),
            ))
            metrics.append(ScoreMetric("route_score", base.score))
        if utilization is not None:
            components.append(("Hallway utilization", utilization, cfg.hallway_utilization_weight))
            metrics.extend((ScoreMetric("hallway_utilization_score", utilization),
                            ScoreMetric("total_hallway_area", sum(r["area"] for r in halls), "square_units"),
                            ScoreMetric("unused_hallway_area", sum(r["area"] for r in halls if not r["used"]), "square_units")))
            for hall in halls:
                if not hall["used"]:
                    findings.append(_finding("UNUSED_HALLWAY",
                                             f"{hall['name']} is unused by the evaluated traffic and privacy paths.",
                                             hall["room_id"]))
        if not any(weight > 0 for _, _, weight in components):
            return _not_applicable(self.key)
        details_payload = {"rules": payload.get("rules", []), "rooms": room_stats,
                         "clearance": cfg.routes.walking_clearance, "components": components,
                         "hallway_utilization": {"score": utilization, "rooms": halls}}
        if context.include_details:
            details_payload["heatmap"] = _coverage_heatmap(footprints, occupied, cfg.heatmap_cell_size)
        return _result(self.key, context,
                       _weighted([(score, weight) for _, score, weight in components]),
                       findings, metrics, details_payload)


@dataclass(frozen=True, slots=True)
class LivingSpaceQualitySettings:
    minimum_share: float = 0.12
    maximum_share: float = 0.35
    zero_below_share: float = 0.04
    zero_above_share: float = 0.65
    living_balance_weight: float = 1.0
    hallway_balance_weight: float = 0.0
    preferred_hallway_ratio: float = 0.5
    zero_score_hallway_ratio: float = 1.0

    def __post_init__(self) -> None:
        if not (0 <= self.zero_below_share < self.minimum_share < self.maximum_share
                < self.zero_above_share <= 1):
            raise ScoringConfigurationError("Living-space share thresholds must be strictly ordered.")
        _weights(self.living_balance_weight, self.hallway_balance_weight)
        require_non_negative(self.preferred_hallway_ratio, "Preferred hallway ratio")
        require_positive(self.zero_score_hallway_ratio, "Zero-score hallway ratio")
        if self.zero_score_hallway_ratio <= self.preferred_hallway_ratio:
            raise ScoringConfigurationError("Zero-score hallway ratio must exceed the preferred ratio.")


class LivingSpaceQualityEvaluator(FloorPlanEvaluator):
    key = LIVING_SPACE_QUALITY_KEY
    settings_type = LivingSpaceQualitySettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        cfg = typed_settings(settings, self.settings_type, str(self.key))
        living = [r for r in context.rooms if r.room_type is RoomType.LIVING_ROOM]
        residential = [r for r in context.rooms
                       if r.room_type not in (RoomType.GARAGE, RoomType.VERANDA)]
        total = sum(room.area for room in residential)
        if not living or total <= 0:
            return _not_applicable(self.key)
        area = sum(room.area for room in living)
        ratio = area / total
        # A share preference must not penalize a range made impossible by the
        # supplied room specifications. Include the specifications of merged
        # hallways via identity redirects, without counting their geometry twice.
        living_ids = {r.room_id for r in living}
        other_ids = {r.room_id for r in residential if r.room_type is not RoomType.LIVING_ROOM}
        other_ids.update(source for source, target in context.identity_redirects.items()
                         if target in other_ids)
        living_min = sum(context.specs_by_id[r].size.min_area for r in living_ids)
        living_max = sum(context.specs_by_id[r].size.max_area for r in living_ids)
        other_min = sum(context.specs_by_id[r].size.min_area for r in other_ids)
        other_max = sum(context.specs_by_id[r].size.max_area for r in other_ids)
        feasible_low = living_min / (living_min + other_max)
        feasible_high = living_max / (living_max + other_min)
        preferred_low = min(cfg.minimum_share, feasible_high)
        preferred_high = max(cfg.maximum_share, feasible_low)
        lower_delta = cfg.minimum_share - cfg.zero_below_share
        upper_delta = cfg.zero_above_share - cfg.maximum_share
        if ratio < preferred_low:
            score = clamp_score(100 * (1 - (preferred_low - ratio) / lower_delta))
        else:
            score = clamp_score(100 * (1 - max(0.0, ratio - preferred_high) / upper_delta))
        findings = []
        if score < 100:
            findings.append(_finding("LIVING_SPACE_IMBALANCE",
                                     "Living-room allocation is unusually small or large.",
                                     *(room.room_id for room in living)))
        metrics = [ScoreMetric("living_area", area, "square_units"),
                   ScoreMetric("residential_area", total, "square_units"),
                   ScoreMetric("living_area_share", ratio),
                   ScoreMetric("effective_minimum_share", preferred_low),
                   ScoreMetric("effective_maximum_share", preferred_high),
                   ScoreMetric("living_balance_score", score)]
        components = [("Living room balance", score, cfg.living_balance_weight)]
        payload: dict[str, object] = {"area": area, "residential_area": total, "share": ratio}
        hallways = [room for room in residential if room.room_type is RoomType.HALLWAY]
        if hallways and cfg.hallway_balance_weight > 0:
            hallway_area = sum(room.area for room in hallways)
            hallway_ratio = hallway_area / area
            hallway_score = _falloff(hallway_ratio, cfg.preferred_hallway_ratio, cfg.zero_score_hallway_ratio)
            components.append(("Hallway-to-living area balance", hallway_score, cfg.hallway_balance_weight))
            metrics.extend((ScoreMetric("hallway_area", hallway_area, "square_units"),
                            ScoreMetric("hallway_to_living_ratio", hallway_ratio),
                            ScoreMetric("hallway_balance_score", hallway_score)))
            payload["hallway_balance"] = {"hallway_area": hallway_area, "living_area": area,
                                           "ratio": hallway_ratio, "score": hallway_score,
                                           "preferred_ratio": cfg.preferred_hallway_ratio,
                                           "zero_score_ratio": cfg.zero_score_hallway_ratio}
            if hallway_score < 100:
                findings.append(_finding("HALLWAY_AREA_IMBALANCE",
                                         "The combined hallway area is high relative to the living area.",
                                         *(r.room_id for r in hallways)))
        if not any(weight > 0 for _, _, weight in components):
            return _not_applicable(self.key)
        payload["components"] = components
        return _result(self.key, context,
                       _weighted([(value, weight) for _, value, weight in components]),
                       findings, metrics, payload)
