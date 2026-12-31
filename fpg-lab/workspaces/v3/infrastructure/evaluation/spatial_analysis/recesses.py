"""Measured exterior-connected rectangular recess pockets from occupied union."""

from __future__ import annotations

from shapely.geometry import LineString, box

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
        if len(sides) != 1 or len(spans) != 1:
            return RuleResult("FP-02", "undetermined", reason="recess does not have a single supported mouth")
        coordinates = list(pocket.exterior.coords)
        if any(abs(a[0]-b[0]) > 1e-8 and abs(a[1]-b[1]) > 1e-8 for a, b in zip(coordinates, coordinates[1:])):
            return RuleResult("FP-02", "undetermined", reason="non-rectilinear pocket sections are unsupported")
        side = next(iter(sides))
        px0, py0, px1, py1 = pocket.bounds
        vertical = side in {"south", "north"}
        levels = sorted({p[1] if vertical else p[0] for p in coordinates})
        for lo, hi in zip(levels, levels[1:]):
            center = (lo + hi) / 2
            section = LineString([(px0-1, center), (px1+1, center)] if vertical else [(center, py0-1), (center, py1+1)])
            cut = pocket.intersection(section)
            if cut.geom_type != "LineString":
                return RuleResult("FP-02", "undetermined", reason="branched pocket sections are unsupported")
        mouth = spans[0].length
        depth = (py1-py0) if vertical else (px1-px0)
        measured.append({"index": index, "mouth_width": mouth, "depth": depth, "area": pocket.area})
        if mouth + 1e-8 < minimum:
            failures.append(_finding("RECESS_MOUTH_TOO_NARROW", "Inward recess mouth is narrower than policy permits.", mouth, minimum, "project units", {"pocket": index}))
        elif depth / mouth > max_ratio + 1e-8:
            failures.append(_finding("RECESS_TOO_DEEP", "Inward recess depth exceeds its permitted mouth-width ratio.", depth / mouth, max_ratio, "ratio", {"pocket": index, "depth": depth, "mouth_width": mouth}))
    return RuleResult("FP-02", "fail" if failures else ("not_applicable" if not measured else "pass"), tuple(failures), freeze({"pockets": measured}))
