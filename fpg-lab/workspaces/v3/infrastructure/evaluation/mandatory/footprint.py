"""Mandatory footprint and occupied-area evaluation."""
from shapely.geometry import Polygon
from ..spatial_analysis.geometry import _recess_result
from .common import _finding, _rr


def evaluate_footprint(requirements, policy, valid, footprint):
    by_id = {}
    # Trusted footprint limit is an actual mandatory policy, otherwise this rule is N/A.
    if requirements.max_occupied_area is None:
        by_id["UT-01"] = _rr("UT-01", status="not_applicable", measurements={"occupied_area": sum(poly.area for poly in valid.values())})
    else:
        occupied = footprint.area
        maximum = float(requirements.max_occupied_area)
        uncertainty = policy.data["numeric"]["area_uncertainty"]
        if occupied > maximum + uncertainty:
            by_id["UT-01"] = _rr("UT-01", [_finding("UT-01", "OCCUPIED_AREA_LIMIT_EXCEEDED", "Occupied area exceeds the trusted requirement.", (), occupied, maximum, "project units²")], measurements={"occupied_area": occupied})
        elif occupied > maximum:
            by_id["UT-01"] = _rr("UT-01", [_finding("UT-01", "OCCUPIED_AREA_WITHIN_NUMERIC_UNCERTAINTY", "Occupied area is too close to the trusted limit to establish satisfaction.", (), occupied, maximum, "project units²")], status="undetermined", measurements={"occupied_area": occupied})
        else:
            by_id["UT-01"] = _rr("UT-01", measurements={"occupied_area": occupied})
    by_id["FP-02"] = _recess_result(footprint, policy)
    # The union may be a MultiPolygon or a Polygon with interior rings.
    voids = 0.0
    if not footprint.is_empty:
        polygons = list(footprint.geoms) if footprint.geom_type == "MultiPolygon" else [footprint]
        voids = sum(Polygon(ring).area for polygon in polygons for ring in polygon.interiors)
    by_id["FP-01"] = _rr("FP-01", [_finding("FP-01", "ENCLOSED_UNALLOCATED_VOID", "Allocated footprint contains an enclosed unallocated void.", (), voids, 0, "project units²")] if voids > 1e-8 else (), measurements={"enclosed_void_area": voids})
    return by_id
