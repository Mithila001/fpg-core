"""Quality measures for the supplied occupied footprint and indoor allocation."""

from __future__ import annotations

from math import sqrt

from shapely.geometry import Polygon
from shapely.ops import unary_union

from ..domain import Candidate, Finding, Policy, Requirements, RoomType, RuleResult, freeze
from ..scoring import band, decreasing


def _polygon(room):
    return Polygon([(float(point.x), float(point.y)) for point in room.polygon.vertices])


def _finding(rule_id, code, message, subjects=(), actual=None, expected=None, units=None):
    return Finding(rule_id, code, message, tuple(subjects), freeze(actual), freeze(expected), units)


def _result(rule_id, score=None, measurements=None, *, status="measured", applicability="applicable", reason=None, findings=()):
    return RuleResult(rule_id, status, tuple(findings), freeze(measurements), reason, applicability, score)


def _setting(policy, rule_id):
    return policy.data["scoring"]["rules"][rule_id]


def _disabled(rule_id, settings):
    return not settings["enabled"]


def _line_turn_count(ring):
    points = list(ring.coords)[:-1]
    count = 0
    for index, point in enumerate(points):
        previous = points[index - 1]
        following = points[(index + 1) % len(points)]
        incoming = (point[0] - previous[0], point[1] - previous[1])
        outgoing = (following[0] - point[0], following[1] - point[1])
        if abs(incoming[0] * outgoing[1] - incoming[1] * outgoing[0]) > 1e-8:
            count += 1
    return count


def _footprint_results(candidate: Candidate, policy: Policy, *, footprint=None, footprint_analysis=None, recess=None):
    ids = ("FP-03", "FP-04", "FP-05")
    rules = {rule_id: _setting(policy, rule_id) for rule_id in ids}
    if not candidate.rooms:
        return (
            _result("FP-03", status="blocked", reason="no valid room geometry is available"),
            _result("FP-04", status="blocked", reason="no valid room geometry is available"),
            _result("FP-05", status="blocked", reason="no valid room geometry is available"),
        )
    try:
        shapes = [(room.id, _polygon(room)) for room in candidate.rooms]
        if any(shape.is_empty or not shape.is_valid or shape.area <= 0 for _, shape in shapes):
            raise ValueError("invalid room polygon")
        occupied = footprint if footprint is not None else unary_union([shape for _, shape in shapes])
    except Exception:
        return tuple(_result(rule_id, status="blocked", reason="valid footprint geometry is unavailable") for rule_id in ids)

    settings = rules["FP-03"]
    if _disabled("FP-03", settings):
        fp03 = _result("FP-03", status="not_applicable", applicability="disabled", reason="disabled by trusted policy")
    elif occupied.geom_type not in {"Polygon", "MultiPolygon"} or any(part.interiors for part in getattr(occupied, "geoms", (occupied,))):
        fp03 = _result("FP-03", status="blocked", reason="footprint perimeter complexity needs simple occupied boundaries")
    else:
        perimeter = footprint_analysis.perimeter if footprint_analysis else occupied.length
        parts = list(occupied.geoms) if occupied.geom_type == "MultiPolygon" else [occupied]
        turns = footprint_analysis.turn_count if footprint_analysis else sum(_line_turn_count(part.exterior) for part in parts)
        preferred_excess = float(settings["preferred_excess_turns"])
        zero_excess = float(settings["zero_excess_turns"])
        # The base is four turns per supported main component. Normalize by
        # occupied area scale so the reference applies across footprint sizes.
        excess = max(0.0, turns - 4.0 * len(parts))
        normalized_excess = excess / max(1.0, sqrt(occupied.area) / 100.0)
        score = decreasing(normalized_excess, preferred_excess, zero_excess)
        short = float(settings["short_step_length"])
        significant = float(settings["significant_step"])
        segments = (footprint_analysis.perimeter_segments if footprint_analysis else
                    tuple((left, right, abs(left[0] - right[0]) + abs(left[1] - right[1]))
                          for part in parts for left, right in zip(part.exterior.coords, list(part.exterior.coords)[1:])))
        short_segments = tuple((left, right, length) for left, right, length in segments
                               if 1e-8 < length <= short and min(abs(left[0] - right[0]), abs(left[1] - right[1])) <= significant)
        short_steps = len(short_segments)
        fp03 = _result("FP-03", score, {"perimeter": perimeter, "turn_count": turns, "excess_turns": excess, "normalized_excess_turns": normalized_excess, "normalization_denominator": max(1.0, sqrt(occupied.area) / 100.0), "short_step_count": short_steps, "short_step_segments": short_segments},
                       findings=([_finding("FP-03", "EXCESS_PERIMETER_COMPLEXITY", "Occupied footprint has excess perimeter turns.", (), normalized_excess, {"preferred_max": preferred_excess, "zero_at": zero_excess}, "normalized turns")] if score < 100 else ()))

    settings = rules["FP-04"]
    if _disabled("FP-04", settings):
        fp04 = _result("FP-04", status="not_applicable", applicability="disabled", reason="disabled by trusted policy")
    else:
        area, perimeter = (footprint_analysis.occupied_area, footprint_analysis.perimeter) if footprint_analysis else (occupied.area, occupied.length)
        if area <= 0:
            fp04 = _result("FP-04", status="blocked", reason="positive occupied area is unavailable")
        else:
            minx, miny, maxx, maxy = occupied.bounds
            width, height = maxx - minx, maxy - miny
            if min(width, height) <= 0:
                fp04 = _result("FP-04", status="blocked", reason="positive footprint extent is unavailable")
                ratio = None
            else:
                aspect = max(width, height) / min(width, height)
                reference_perimeter = 2.0 * (sqrt(area * aspect) + sqrt(area / aspect))
                ratio = perimeter / reference_perimeter
            if ratio is None:
                return fp03, fp04, (_result("FP-05", status="blocked", reason="recess analysis requires a usable footprint"),)
            preferred = float(settings["preferred_perimeter_ratio"])
            zero = float(settings["zero_perimeter_ratio"])
            score = decreasing(ratio, preferred, zero)
            fp04 = _result("FP-04", score, {"occupied_area": area, "perimeter": perimeter, "bbox_aspect_ratio": aspect, "reference_rectangle_perimeter": reference_perimeter, "perimeter_ratio_to_equal_area_reference_rectangle": ratio},
                           findings=([_finding("FP-04", "INEFFICIENT_FOOTPRINT_PERIMETER", "Occupied footprint perimeter is high relative to its area.", (), ratio, {"preferred_max": preferred, "zero_at": zero}, "ratio")] if score < 100 else ()))

    settings = rules["FP-05"]
    if _disabled("FP-05", settings):
        fp05 = _result("FP-05", status="not_applicable", applicability="disabled", reason="disabled by trusted policy")
    else:
        from ..spatial_analysis.recesses import analyze_recesses

        if recess is None:
            recess = analyze_recesses(occupied, policy)
        if recess.status == "undetermined":
            fp05 = _result("FP-05", status="blocked", applicability="unknown", reason=recess.reason or "complete pocket enumeration is unavailable")
        else:
            pockets = tuple(recess.measurements["pockets"])
            if not pockets:
                fp05 = _result("FP-05", 100.0, {"pockets": (), "weighted_pocket_share": 0.0})
            else:
                recess_policy = policy.data["rules"]["inward_recess"]
                max_ratio = float(recess_policy["max_depth_to_width"])
                preferred_ratio = float(settings["preferred_recess_ratio"])
                preferred_share = float(settings["preferred_pocket_share"])
                zero_share = float(settings["zero_pocket_share"])
                occupied_area = occupied.area
                weighted_area = 0.0
                measured = []
                for pocket in pockets:
                    mouth = float(pocket["mouth_width"])
                    depth = float(pocket["depth"])
                    ratio = depth / mouth if mouth else float("inf")
                    # FP-02 already owns illegal narrow/deep pockets; exclude them
                    # so the hard failure is not scored a second time as quality.
                    if mouth < float(recess_policy["min_width"]) or ratio > max_ratio:
                        continue
                    severity = min(1.0, max(0.0, (ratio - preferred_ratio) / (max_ratio - preferred_ratio)))
                    area = float(pocket["area"])
                    weighted_area += area * severity
                    measured.append({"mouth_width": mouth, "depth": depth, "depth_to_width_ratio": ratio, "severity": severity, "area": area})
                share = weighted_area / occupied_area if occupied_area > 0 else 0.0
                score = decreasing(share, preferred_share, zero_share)
                fp05 = _result("FP-05", score, {"pockets": tuple(measured), "weighted_pocket_area": weighted_area, "occupied_area": occupied_area, "weighted_pocket_share": share},
                               findings=([_finding("FP-05", "INEFFICIENT_RECESS_POCKETS", "Shallow exterior-connected pockets occupy a notable weighted share of the footprint.", (), share, {"preferred_max": preferred_share, "zero_at": zero_share}, "share")] if score < 100 else ()))
    return fp03, fp04, fp05


def _utilization_results(candidate: Candidate, policy: Policy):
    indoor = {RoomType.BEDROOM, RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM, RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.DINING_ROOM, RoomType.HALLWAY}
    try:
        areas = {room.id: _polygon(room).area for room in candidate.rooms}
        if any(area <= 0 for area in areas.values()):
            raise ValueError("nonpositive room area")
    except Exception:
        return (
            _result("UT-02", status="blocked", reason="valid room areas are unavailable"),
            _result("UT-03", status="blocked", reason="valid room areas are unavailable"),
        )
    hallway_area = sum(areas[room.id] for room in candidate.rooms if room.type == RoomType.HALLWAY)
    living_area = sum(areas[room.id] for room in candidate.rooms if room.type == RoomType.LIVING_ROOM)
    settings = _setting(policy, "UT-02")
    if not settings["enabled"]:
        ut02 = _result("UT-02", status="not_applicable", applicability="disabled", reason="disabled by trusted policy")
    elif hallway_area <= 0:
        ut02 = _result("UT-02", status="not_applicable", applicability="not_applicable", reason="candidate has no separately modeled hallway; direct circulation is not penalized")
    else:
        denominator_types = {RoomType(room_type) for room_type in settings["denominator_room_types"]}
        indoor_area = sum(areas[room.id] for room in candidate.rooms if room.type in denominator_types)
        if indoor_area <= 0:
            return (
                _result("UT-02", status="blocked", reason="hallway efficiency has no relevant indoor area denominator"),
                _result("UT-03", status="blocked", reason="valid room areas are unavailable"),
            )
        ratio = hallway_area / indoor_area
        preferred = float(settings["preferred_hallway_indoor_ratio"])
        zero = float(settings["zero_hallway_indoor_ratio"])
        score = decreasing(ratio, preferred, zero)
        ut02 = _result("UT-02", score, {"hallway_area": hallway_area, "relevant_indoor_allocated_area": indoor_area,
                                        "denominator_room_types": tuple(sorted(item.value for item in denominator_types)),
                                        "hallway_to_indoor_ratio": ratio},
                       findings=([_finding("UT-02", "EXCESS_HALLWAY_AREA", "Hallway area is large relative to relevant indoor allocated area.", tuple(sorted(room.id for room in candidate.rooms if room.type == RoomType.HALLWAY)), ratio, {"preferred_max": preferred, "zero_at": zero}, "ratio")] if score < 100 else ()))

    settings = _setting(policy, "UT-03")
    if not settings["enabled"]:
        ut03 = _result("UT-03", status="not_applicable", applicability="disabled", reason="disabled by trusted policy")
    elif living_area <= 0:
        ut03 = _result("UT-03", status="not_applicable", applicability="not_applicable", reason="candidate has no living room")
    else:
        indoor_area = sum(areas[room.id] for room in candidate.rooms if room.type in indoor)
        share = living_area / indoor_area if indoor_area else 0.0
        low = float(settings["zero_below_share"])
        preferred_min = float(settings["preferred_min_share"])
        preferred_max = float(settings["preferred_max_share"])
        high = float(settings["zero_above_share"])
        score = band(share, low, preferred_min, preferred_max, high)
        ut03 = _result("UT-03", score, {"living_area": living_area, "indoor_allocated_area": indoor_area, "living_share": share},
                       findings=([_finding("UT-03", "LIVING_SHARE_OUTSIDE_PREFERENCE", "Living-room area share is outside the preferred range.", tuple(sorted(room.id for room in candidate.rooms if room.type == RoomType.LIVING_ROOM)), share, {"preferred_min": preferred_min, "preferred_max": preferred_max}, "share")] if score < 100 else ()))
    return ut02, ut03


def evaluate(candidate: Candidate, requirements: Requirements, policy: Policy, *, footprint=None, footprint_analysis=None, recess=None) -> tuple[RuleResult, ...]:
    """Evaluate FP-03..05 and UT-02..03 without altering candidate geometry."""
    del requirements  # These rules use submitted occupied geometry and trusted policy only.
    return (*_footprint_results(candidate, policy, footprint=footprint, footprint_analysis=footprint_analysis, recess=recess), *_utilization_results(candidate, policy))
