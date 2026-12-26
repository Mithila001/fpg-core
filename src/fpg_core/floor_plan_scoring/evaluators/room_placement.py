"""Final-plan exterior compliance and placement preferences."""
from __future__ import annotations

from dataclasses import dataclass
from statistics import mean
from typing import Any

from ...domain import RoomType
from ...geometry_analysis import (
    DirectionalExposure,
    directional_exposure,
    is_rectilinear,
)
from ..context import NormalizedRoom, ScoringContext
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

EXTERIOR_EXPOSURE_COMPLIANCE_KEY = EvaluatorKey("exterior_exposure_compliance")
ROOM_PLACEMENT_QUALITY_KEY = EvaluatorKey("room_placement_quality")

_BATHROOMS = (RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM)
_SIDES = ("front", "back", "left", "right")


def _valid_geometry(context: ScoringContext) -> bool:
    union = context.room_union
    return bool(
        union is not None and not union.is_empty and union.is_valid
        and all(r.area > 0 and r.polygon.is_valid and is_rectilinear(r.points, 1e-6)
                for r in context.rooms)
        and sum(r.area for r in context.rooms) - union.area <= 1e-6
    )


def _exposure(context: ScoringContext, room: NormalizedRoom, side: str) -> DirectionalExposure:
    return context._measure(("directional_exposure", room.room_id, side), lambda:
        directional_exposure(room.polygon, {
            r.room_id: r.polygon for r in context.rooms if r.room_id != room.room_id
        }, side)
    )


def _exposure_row(context, room, sides, target, *, forbidden=False, tolerance=1e-6):
    measurements = [(side, _exposure(context, room, side)) for side in sides]
    # For a minimum, disconnected exposed walls must not be added together.
    # For forbidden exposure, any outward-visible segment is enough to fail.
    actual = (sum(m.exposed_length for _, m in measurements) if forbidden
              else max(m.longest_exposed_segment for _, m in measurements))
    passed = actual <= tolerance if forbidden else actual + tolerance >= target
    score = (100.0 if passed else 0.0) if forbidden else clamp_score(100 * actual / target)
    return {
        "room_id": room.room_id, "name": room.name, "actual": actual,
        "target": target, "unit": "units", "passed": passed, "score": score,
        "ring": room.points,
        "segments": [{"side": side, "points": list(line.coords), "length": line.length}
                     for side, measurement in measurements for line in measurement.exposed],
    }


@dataclass(frozen=True, slots=True)
class ExteriorExposureComplianceSettings:
    rear_minimum_length: float = 10.0
    bathroom_minimum_length: float = 10.0
    bedroom_minimum_length: float = 20.0
    kitchen_minimum_length: float = 20.0
    tolerance: float = 1e-6

    def __post_init__(self) -> None:
        for name in ("rear_minimum_length", "bathroom_minimum_length",
                     "bedroom_minimum_length", "kitchen_minimum_length"):
            require_positive(getattr(self, name), name)
        require_non_negative(self.tolerance, "Exposure tolerance")


class ExteriorExposureComplianceEvaluator(FloorPlanEvaluator):
    key = EXTERIOR_EXPOSURE_COMPLIANCE_KEY
    settings_type = ExteriorExposureComplianceSettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        cfg = typed_settings(settings, self.settings_type, str(self.key))
        if not _valid_geometry(context):
            # Unsafe geometry must never silently satisfy a critical rule.
            return EvaluatorResult(
                self.key, EvaluationStatus.COMPLETED, 0.0,
                (ScoreFinding("EXPOSURE_GEOMETRY_UNAVAILABLE",
                              "Valid non-overlapping rectilinear geometry is required for exposure compliance.",
                              FindingSeverity.ERROR),),
            )
        checks = []
        findings = []

        def check(rule_id, label, types, sides, target, *, any_room=False, forbidden=False):
            rows = [_exposure_row(context, r, sides, target, forbidden=forbidden,
                                  tolerance=cfg.tolerance)
                    for r in context.rooms if r.room_type in types]
            passed = (any(r["passed"] for r in rows) if any_room
                      else all(r["passed"] for r in rows)) if rows else None
            checks.append({"id": rule_id, "label": label, "passed": passed,
                           "match": "any" if any_room else "all",
                           "forbidden": forbidden, "rooms": rows})
            if passed is not False:
                return
            if any_room:
                findings.append(ScoreFinding(
                    "REAR_EXPOSURE_REQUIRED",
                    f"No kitchen or hallway has {target:g} units of continuous back exposure.",
                    FindingSeverity.ERROR, tuple(r["room_id"] for r in rows),
                ))
                return
            for row in rows:
                if not row["passed"]:
                    message = (
                        f"{row['name']} has {row['actual']:.2f} units of outward-visible front wall."
                        if forbidden else
                        f"{row['name']} has only {row['actual']:.2f} of {target:g} required continuous exterior units."
                    )
                    findings.append(ScoreFinding(
                        rule_id.upper(), message, FindingSeverity.ERROR, (row["room_id"],),
                        (ScoreMetric("exposure_length", row["actual"], "units"),),
                    ))

        check("rear_exposure", "Kitchen or hallway · back exposure",
              (RoomType.KITCHEN, RoomType.HALLWAY), ("back",), cfg.rear_minimum_length, any_room=True)
        check("bedroom_exposure", "Every bedroom · exterior exposure",
              (RoomType.BEDROOM,), _SIDES, cfg.bedroom_minimum_length)
        check("kitchen_exposure", "Every kitchen · exterior exposure",
              (RoomType.KITCHEN,), _SIDES, cfg.kitchen_minimum_length)
        check("bathroom_exposure", "Every bathroom · exterior exposure",
              _BATHROOMS, _SIDES, cfg.bathroom_minimum_length)
        check("bathroom_front_exposure", "Bathrooms · no front exposure",
              _BATHROOMS, ("front",), 0.0, forbidden=True)
        applicable = [c for c in checks if c["passed"] is not None]
        payload = {"checks": checks} if context.include_details else None
        if not applicable:
            return EvaluatorResult(self.key, EvaluationStatus.NOT_APPLICABLE, None,
                                   visualization_payload=payload)
        failed = sum(c["passed"] is False for c in applicable)
        return EvaluatorResult(
            self.key, EvaluationStatus.COMPLETED, 0.0 if failed else 100.0,
            tuple(findings),
            (ScoreMetric("applicable_rule_count", len(applicable)),
             ScoreMetric("failed_rule_count", failed)),
            payload,
        )


@dataclass(frozen=True, slots=True)
class RoomPlacementQualitySettings:
    kitchen_rear_fraction: float = 0.5
    dining_minimum_length: float = 20.0
    bathroom_front_setback: float = 20.0
    kitchen_weight: float = 40.0
    dining_weight: float = 30.0
    bathroom_weight: float = 30.0

    def __post_init__(self) -> None:
        if not 0 < self.kitchen_rear_fraction <= 1:
            raise ScoringConfigurationError("Kitchen rear fraction must be in (0, 1].")
        require_positive(self.dining_minimum_length, "Dining exterior length")
        require_positive(self.bathroom_front_setback, "Bathroom front setback")
        for weight in (self.kitchen_weight, self.dining_weight, self.bathroom_weight):
            require_non_negative(weight, "Room placement weight")
        if not any((self.kitchen_weight, self.dining_weight, self.bathroom_weight)):
            raise ScoringConfigurationError("At least one room placement weight is required.")


class RoomPlacementQualityEvaluator(FloorPlanEvaluator):
    key = ROOM_PLACEMENT_QUALITY_KEY
    settings_type = RoomPlacementQualitySettings

    def evaluate(self, context: ScoringContext, settings: object) -> EvaluatorResult:
        cfg = typed_settings(settings, self.settings_type, str(self.key))
        if not _valid_geometry(context):
            return EvaluatorResult(self.key, EvaluationStatus.NOT_APPLICABLE, None)
        assert context.room_union is not None
        minx, front, maxx, back = context.room_union.bounds
        depth = back - front
        checks: list[dict[str, Any]] = []
        findings = []

        def group(rule_id, label, weight, rows, reference=None):
            score = mean(r["score"] for r in rows) if rows else None
            checks.append({"id": rule_id, "label": label, "weight": weight, "score": score,
                           "rooms": rows, "reference_line": reference})
            if weight <= 0:
                return
            for row in rows:
                if row["score"] < 100 - 1e-6:
                    findings.append(ScoreFinding(
                        rule_id.upper(), f"{row['name']} does not meet the preferred {label.lower()}.",
                        FindingSeverity.WARNING, (row["room_id"],),
                        (ScoreMetric("placement_score", row["score"]),),
                    ))

        def position_row(room, actual, target, unit):
            return {"room_id": room.room_id, "name": room.name, "actual": actual,
                    "target": target, "unit": unit, "score": clamp_score(100 * actual / target),
                    "ring": room.points, "segments": []}

        kitchens = [position_row(r, (r.polygon.bounds[3] - front) / depth,
                                 cfg.kitchen_rear_fraction, "ratio")
                    for r in context.rooms if r.room_type is RoomType.KITCHEN]
        rear_line = front + depth * cfg.kitchen_rear_fraction
        group("kitchen_rear_position", "Kitchen rear position", cfg.kitchen_weight, kitchens,
              [(minx, rear_line), (maxx, rear_line)])
        dining = [_exposure_row(context, r, _SIDES, cfg.dining_minimum_length)
                  for r in context.rooms if r.room_type is RoomType.DINING_ROOM]
        group("dining_exposure", "Dining exterior exposure", cfg.dining_weight, dining)
        baths = [position_row(r, r.polygon.bounds[1] - front, cfg.bathroom_front_setback, "units")
                 for r in context.rooms if r.room_type in _BATHROOMS]
        setback = min(back, front + cfg.bathroom_front_setback)
        group("bathroom_front_setback", "Bathroom front setback", cfg.bathroom_weight, baths,
              [(minx, setback), (maxx, setback)])
        applicable = [c for c in checks if c["score"] is not None and c["weight"] > 0]
        payload = {"checks": checks} if context.include_details else None
        if not applicable:
            return EvaluatorResult(self.key, EvaluationStatus.NOT_APPLICABLE, None,
                                   visualization_payload=payload)
        scale = max(c["weight"] for c in applicable)
        score = sum(c["score"] * (c["weight"] / scale) for c in applicable) / sum(
            c["weight"] / scale for c in applicable
        )
        return EvaluatorResult(
            self.key, EvaluationStatus.COMPLETED, clamp_score(score), tuple(findings),
            tuple(ScoreMetric(c["id"] + "_score", c["score"]) for c in applicable),
            payload,
        )
