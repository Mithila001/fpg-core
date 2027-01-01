"""Stage-specific geometric integrity and footprint policy checks."""

from shapely.geometry import LineString
from ..domain import Candidate, Requirements
from ..spatial_analysis.geometry import _shape, _linear_length
from .common import _finding, _rr


def _evaluate_geometry(candidate: Candidate, req: Requirements, shapes, policy, *, stage="all", footprint_analysis=None):
    if stage not in {"all", "foundational", "critical"}:
        raise ValueError("geometry stage must be all, foundational, or critical")
    results = []
    buildable = _shape(req.buildable)
    valid = {key: shape for key, shape in shapes.items() if shape.is_valid and shape.area > 0 and len(shape.exterior.coords) >= 5}

    if stage in {"all", "foundational"}:
        failures = []
        for room in candidate.rooms:
            poly = shapes[room.id]
            coords = list(poly.exterior.coords)
            simple = poly.is_valid and not poly.is_empty and poly.area > 0 and len(set(coords[:-1])) >= 4
            orthogonal = all(abs(a[0] - b[0]) < 1e-9 or abs(a[1] - b[1]) < 1e-9 for a, b in zip(coords, coords[1:], strict=False))
            if not simple or not orthogonal or poly.interiors:
                failures.append(_finding("GE-01", "ROOM_POLYGON_UNSUPPORTED", "Room must be one simple, positive-area, hole-free rectilinear polygon.", (room.id,), {"valid": poly.is_valid, "area": poly.area, "rectilinear": orthogonal}, "simple orthogonal polygon", "project units²"))
        results.append(_rr("GE-01", failures))
        failures, uncertain = [], []
        ids = sorted(valid)
        area_tolerance = policy.data["numeric"]["area_uncertainty"]
        ownership = []
        for i, left in enumerate(ids):
            for right in ids[i + 1:]:
                overlap = valid[left].intersection(valid[right]).area
                if overlap > 1e-8:
                    shared = valid[left].boundary.intersection(valid[right].boundary)
                    if shared.geom_type != "Point" and shared.length > 1e-8:
                        ownership.append(_finding("GE-05", "AMBIGUOUS_WALL_OWNERSHIP", "Shared wall ownership is ambiguous because the room interiors overlap.", (left, right)))
                if overlap > area_tolerance:
                    failures.append(_finding("GE-03", "ROOM_INTERIOR_OVERLAP", "Room interiors overlap.", (left, right), overlap, 0, "project units²"))
                elif overlap > 0:
                    uncertain.extend((left, right))
        results.append(_rr("GE-03", failures, status="undetermined" if uncertain and not failures else None,
                           reason="interior overlap is within numeric uncertainty" if uncertain and not failures else None,
                           measurements={"uncertain_subjects": tuple(sorted(set(uncertain))), "analysis_complete": not uncertain}))
        # Preserve the tighter legacy detector as a diagnostic so consolidation cannot weaken overlap detection.
        results.append(_rr("GE-05", ownership))

    graph = {key: set() for key in valid}
    if stage in {"all", "critical"}:
        failures, uncertain = [], []
        tolerance = policy.data["numeric"]["area_uncertainty"]
        distance_tolerance = policy.data["numeric"]["distance_uncertainty"]
        for room_id, poly in valid.items():
            outside = poly.difference(buildable).area
            if outside > tolerance:
                failures.append(_finding("GE-02", "ROOM_OUTSIDE_BUILDABLE", "Room area extends outside the trusted buildable polygon.", (room_id,), outside, 0, "project units²"))
            elif outside > 0:
                uncertain.append(room_id)
        for opening in candidate.openings:
            line = LineString([(float(p.x), float(p.y)) for p in opening.segment])
            outside = line.difference(buildable).length
            if outside > distance_tolerance:
                failures.append(_finding("GE-02", "OPENING_OUTSIDE_BUILDABLE", "Opening extends outside the trusted buildable polygon.", (opening.id,), outside, 0, "project units"))
            elif outside > 0:
                uncertain.append(opening.id)
        results.append(_rr("GE-02", failures, status="undetermined" if uncertain and not failures else None,
                           reason="containment is within numeric uncertainty" if uncertain and not failures else None,
                           measurements={"uncertain_subjects": tuple(sorted(uncertain)), "analysis_complete": not uncertain}))
        ids = sorted(valid)
        if footprint_analysis is not None:
            boundaries = footprint_analysis.shared_boundaries
        else:
            boundaries = ((left, right, _linear_length(valid[left].boundary.intersection(valid[right].boundary)))
                          for i, left in enumerate(ids) for right in ids[i + 1:])
        for left, right, length in boundaries:
            if length > 1e-8:
                graph[left].add(right)
                graph[right].add(left)
        components, remaining = [], set(graph)
        while remaining:
            root = min(remaining)
            found, queue = {root}, [root]
            while queue:
                for nxt in graph[queue.pop()]:
                    if nxt not in found:
                        found.add(nxt)
                        queue.append(nxt)
            remaining -= found
            components.append(sorted(found))
        failures = []
        if len(components) > 1:
            failures.append(_finding("GE-04", "DISCONNECTED_OCCUPIED_COMPONENTS", "Occupied rooms do not form one positive-length boundary-connected component.", tuple(room for part in components for room in part), len(components), 1, "components"))
        results.append(_rr("GE-04", failures, measurements={"components": components}))
    return results, valid, buildable, graph
