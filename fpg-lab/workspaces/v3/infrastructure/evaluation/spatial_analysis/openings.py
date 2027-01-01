"""Opening measurements against continuous, owner-specific wall runs."""

from __future__ import annotations

from math import hypot

from shapely.geometry import LineString


def wall_run_clearances(opening, owner_shapes, tolerance: float = 1e-8):
    """Return endpoint clearances for each owner wall run containing an opening.

    Collinear boundary pieces are joined conceptually by projected intervals. A
    gap breaks the run, so a nearby but separate wall segment cannot inflate it.
    """
    (ax, ay), (bx, by) = [tuple(map(float, point)) for point in opening.coords]
    horizontal = abs(ay - by) <= tolerance
    fixed = ay if horizontal else ax
    start, end = sorted((ax, bx) if horizontal else (ay, by))
    results = []
    for owner_id, shape in owner_shapes:
        intervals = []
        coords = list(shape.exterior.coords)
        for p, q in zip(coords, coords[1:]):
            x0, y0 = p
            x1, y1 = q
            if horizontal and abs(y0 - fixed) <= tolerance and abs(y1 - fixed) <= tolerance:
                lo, hi = sorted((x0, x1))
            elif not horizontal and abs(x0 - fixed) <= tolerance and abs(x1 - fixed) <= tolerance:
                lo, hi = sorted((y0, y1))
            else:
                continue
            if hi >= start - tolerance and lo <= end + tolerance:
                intervals.append((lo, hi))
        if not intervals:
            continue
        intervals.sort()
        components = []
        for lo, hi in intervals:
            if components and lo <= components[-1][1] + tolerance:
                components[-1] = (components[-1][0], max(components[-1][1], hi))
            else:
                components.append((lo, hi))
        run = next(((lo, hi) for lo, hi in components if lo <= start + tolerance and hi >= end - tolerance), None)
        if run is None:
            continue
        results.append({"room_id": owner_id, "run_start": run[0], "run_end": run[1],
                        "start_clearance": max(0.0, start - run[0]),
                        "end_clearance": max(0.0, run[1] - end)})
    return tuple(results)


def minimum_wall_end_clearance(opening, owner_shapes, tolerance: float = 1e-8):
    runs = wall_run_clearances(opening, owner_shapes, tolerance)
    if not runs:
        return None, ()
    clearance = min(min(run["start_clearance"], run["end_clearance"]) for run in runs)
    return clearance, runs
