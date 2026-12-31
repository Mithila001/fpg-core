"""Measured exterior-connected rectangular recess pockets from occupied union."""

from __future__ import annotations

from shapely.geometry import box

from ..domain import Finding, RuleResult, freeze


def _finding(code: str, message: str, actual=None, expected=None, units=None, evidence=None):
    return Finding("FP-02", code, message, (), freeze(actual), freeze(expected), units, freeze(evidence))


def analyze_recesses(footprint, policy) -> RuleResult:
    """Return complete supported pocket measurements or an honest unknown result."""
    if footprint.is_empty or footprint.geom_type != "Polygon":
        return RuleResult("FP-02", "undetermined", reason="recess analysis requires one valid polygon footprint")
    envelope = box(*footprint.bounds)
    remainder = envelope.difference(footprint)
    components = list(remainder.geoms) if remainder.geom_type == "MultiPolygon" else ([] if remainder.is_empty else [remainder])
    if not components:
        return RuleResult("FP-02", "not_applicable", measurements=freeze({"pockets": ()}))
    minimum = policy.data["rules"]["inward_recess"]["min_width"]
    max_ratio = policy.data["rules"]["inward_recess"]["max_depth_to_width"]
    failures, measured = [], []
    for index, pocket in enumerate(components):
        if pocket.geom_type != "Polygon" or not pocket.is_valid:
            return RuleResult("FP-02", "undetermined", reason="pocket decomposition produced unsupported geometry")
        shared = pocket.boundary.intersection(envelope.boundary)
        spans = list(shared.geoms) if shared.geom_type == "MultiLineString" else ([shared] if shared.geom_type == "LineString" else [])
        x0, y0, x1, y1 = envelope.bounds
        sides = set()
        for span in spans:
            sx0, sy0, sx1, sy1 = span.bounds
            if abs(sy0 - y0) < 1e-8 and abs(sy1 - y0) < 1e-8:
                sides.add("south")
            if abs(sy0 - y1) < 1e-8 and abs(sy1 - y1) < 1e-8:
                sides.add("north")
            if abs(sx0 - x0) < 1e-8 and abs(sx1 - x0) < 1e-8:
                sides.add("west")
            if abs(sx0 - x1) < 1e-8 and abs(sx1 - x1) < 1e-8:
                sides.add("east")
        # Corner subtraction is an ordinary offset. One straight mouth is the supported pocket model.
        if len(sides) >= 2:
            continue
        if len(sides) != 1 or len(spans) != 1 or not pocket.equals(box(*pocket.bounds)):
            return RuleResult("FP-02", "undetermined", reason="recess mouth or section is not a single rectangular pocket")
        mouth = spans[0].length
        depth = pocket.area / mouth if mouth else float("inf")
        measured.append({"index": index, "mouth_width": mouth, "depth": depth})
        if mouth + 1e-8 < minimum:
            failures.append(_finding("RECESS_MOUTH_TOO_NARROW", "Inward recess mouth is narrower than policy permits.", mouth, minimum, "project units", {"pocket": index}))
        elif depth / mouth > max_ratio + 1e-8:
            failures.append(_finding("RECESS_TOO_DEEP", "Inward recess depth exceeds its permitted mouth-width ratio.", depth / mouth, max_ratio, "ratio", {"pocket": index, "depth": depth, "mouth_width": mouth}))
    return RuleResult("FP-02", "fail" if failures else ("not_applicable" if not measured else "pass"), tuple(failures), freeze({"pockets": measured}))
