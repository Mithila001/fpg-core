"""Authoritative section-level measurements for footprint recesses."""

from __future__ import annotations

from shapely.geometry import box
from shapely.ops import unary_union

from ..domain import Finding, RuleResult, freeze
from ._recess_detection import detect_recesses


def _rings(geometry):
    polygons = (geometry,) if geometry.geom_type == "Polygon" else tuple(geometry.geoms)
    return tuple(tuple((float(x), float(y)) for x, y in polygon.exterior.coords) for polygon in polygons)


def _line_coordinates(geometry):
    if geometry.is_empty:
        return ()
    if geometry.geom_type == "LineString":
        return tuple(tuple(map(float, point)) for point in geometry.coords)
    return tuple(point for part in getattr(geometry, "geoms", ()) for point in _line_coordinates(part))


def _polygons(geometry):
    if geometry.is_empty:
        return ()
    if geometry.geom_type == "Polygon":
        return (geometry,)
    return tuple(polygon for part in getattr(geometry, "geoms", ()) for polygon in _polygons(part))


def _lines(geometry):
    if geometry.is_empty:
        return ()
    if geometry.geom_type == "LineString":
        return (geometry,)
    return tuple(line for part in getattr(geometry, "geoms", ()) for line in _lines(part))


def analyze_recesses(footprint, policy) -> RuleResult:
    """Measure simple, branched and perpendicular recess sections without repairing geometry."""
    if footprint.is_empty or not footprint.is_valid or footprint.geom_type not in {"Polygon", "MultiPolygon"}:
        return RuleResult("FP-02", "undetermined", reason="recess analysis requires a valid occupied footprint")

    config = policy.data["rules"]["inward_recess"]
    tolerance = float(policy.data["numeric"]["distance_uncertainty"])
    recesses = detect_recesses(footprint, tolerance, include_section_entrances=True)
    measured = []
    findings = []
    incomplete = False
    maximum_level = int(config["max_nesting"])
    for index, recess in enumerate(recesses):
        mouth = float(recess.entrance.length)
        if mouth <= tolerance:
            incomplete = True
            continue
        sections = []
        for section_index, section in enumerate(recess.sections):
            width, depth = float(section.width), float(section.depth)
            if width <= tolerance or depth < -tolerance:
                incomplete = True
                continue
            ratio = max(0.0, depth) / width
            section_data = {
                "index": section_index, "width": width, "depth": max(0.0, depth),
                "depth_to_width_ratio": ratio, "area": float(section.polygon.area),
                "level": int(section.level), "parents": tuple(section.parents),
                "direction": tuple(section.direction), "polygon_rings": _rings(section.polygon),
                "entrance": _line_coordinates(section.entrance) if section.entrance is not None else (),
            }
            sections.append(section_data)
            if width + tolerance < float(config["min_width"]):
                findings.append(Finding("FP-02", "RECESS_SECTION_TOO_NARROW", "An inward-recess section is narrower than policy permits.", (), freeze(width), freeze(config["min_width"]), "project units", freeze({"recess": index, "section": section_index})))
            if ratio > float(config["max_depth_to_width"]) + tolerance:
                findings.append(Finding("FP-02", "RECESS_SECTION_TOO_DEEP", "An inward-recess section exceeds its permitted depth-to-width ratio.", (), freeze(ratio), freeze(config["max_depth_to_width"]), "ratio", freeze({"recess": index, "section": section_index, "depth": depth, "width": width})))
            if section.level > maximum_level:
                findings.append(Finding("FP-02", "RECESS_NESTING_LIMIT_EXCEEDED", "An inward-recess section exceeds the configured nesting limit.", (), freeze(section.level), freeze(maximum_level), "levels", freeze({"recess": index, "section": section_index})))
        if recess.branch_count > int(config["max_branches"]):
            findings.append(Finding("FP-02", "RECESS_BRANCH_LIMIT_EXCEEDED", "An inward recess exceeds the configured branch limit.", (), freeze(recess.branch_count), freeze(config["max_branches"]), "branches", freeze({"recess": index})))
        overall_ratio = float(recess.depth) / mouth
        measured.append({
            "index": index, "mouth_width": mouth, "depth": float(recess.depth),
            "depth_to_width_ratio": overall_ratio, "area": float(recess.polygon.area),
            "branch_count": int(recess.branch_count), "direction": tuple(recess.direction),
            "entrance": tuple(tuple(map(float, point)) for point in recess.entrance.coords),
            "polygon_rings": _rings(recess.polygon), "sections": tuple(sections),
        })
        if mouth + tolerance < float(config["min_width"]):
            findings.append(Finding("FP-02", "RECESS_MOUTH_TOO_NARROW", "Inward recess mouth is narrower than policy permits.", (), freeze(mouth), freeze(config["min_width"]), "project units", freeze({"recess": index})))
        if overall_ratio > float(config["max_depth_to_width"]) + tolerance:
            findings.append(Finding("FP-02", "RECESS_TOO_DEEP", "Inward recess depth exceeds its permitted mouth-width ratio.", (), freeze(overall_ratio), freeze(config["max_depth_to_width"]), "ratio", freeze({"recess": index, "depth": recess.depth, "mouth_width": mouth})))

    # Detect single-side envelope pockets that the section sweep could not classify.
    # Corner offsets touch two envelope sides and are intentionally excluded.
    if not footprint.is_empty:
        min_x, min_y, max_x, max_y = footprint.bounds
        envelope = box(min_x, min_y, max_x, max_y)
        unoccupied = envelope.difference(footprint)
        detected = unary_union([recess.polygon for recess in recesses]) if recesses else None
        for pocket in _polygons(unoccupied):
            sides = set()
            for span in _lines(pocket.boundary.intersection(envelope.boundary)):
                x0, y0, x1, y1 = span.bounds
                if abs(y0 - min_y) <= tolerance and abs(y1 - min_y) <= tolerance: sides.add("south")
                if abs(y0 - max_y) <= tolerance and abs(y1 - max_y) <= tolerance: sides.add("north")
                if abs(x0 - min_x) <= tolerance and abs(x1 - min_x) <= tolerance: sides.add("west")
                if abs(x0 - max_x) <= tolerance and abs(x1 - max_x) <= tolerance: sides.add("east")
            if len(sides) == 1 and (detected is None or pocket.difference(detected).area > tolerance * tolerance):
                incomplete = True

    priority = {"RECESS_TOO_DEEP": 0, "RECESS_MOUTH_TOO_NARROW": 1, "RECESS_SECTION_TOO_DEEP": 2}
    findings.sort(key=lambda item: priority.get(item.code, 3))
    if incomplete:
        return RuleResult("FP-02", "fail" if findings else "undetermined", tuple(findings), freeze({"pockets": tuple(measured), "analysis_complete": False}), "one or more recess sections could not be measured within geometric tolerance")
    if not measured:
        return RuleResult("FP-02", "not_applicable", measurements=freeze({"pockets": ()}), applicability="not_applicable")
    return RuleResult("FP-02", "fail" if findings else "pass", tuple(findings), freeze({"pockets": tuple(measured)}))
