"""Shared measurements for submitted openings and their owner walls."""

from __future__ import annotations

from dataclasses import dataclass

from shapely.geometry import LineString

from .openings import wall_run_clearances


@dataclass(frozen=True, slots=True)
class OpeningGeometry:
    opening_id: str
    length: float
    orientation: str
    owners: tuple[str, ...]
    wall_association: str
    wall_runs: tuple[dict, ...]
    endpoint_clearances: tuple[float, float] | None
    minimum_end_clearance: float | None
    remaining_wall_segments: tuple[float, ...]
    remaining_contiguous_length: float
    pedestrian_portal_eligible: bool


@dataclass(frozen=True, slots=True)
class OpeningAnalysis:
    openings: tuple[OpeningGeometry, ...]
    overlaps: tuple[tuple[str, str, float], ...]
    spacing: tuple[tuple[str, str, float], ...]

    def by_id(self):
        return {item.opening_id: item for item in self.openings}


def analyze_openings(candidate, shapes, matched_ids, navigable_ids=(), tolerance=1e-7):
    records = []
    lines = {}
    for opening in candidate.openings:
        line = LineString([(float(point.x), float(point.y)) for point in opening.segment])
        lines[opening.id] = line
        owners = tuple(owner for owner in opening.rooms if owner in shapes)
        matched = opening.id in matched_ids
        runs = wall_run_clearances(line, tuple((owner, shapes[owner]) for owner in owners), tolerance) if matched else ()
        clearances = None
        remaining = ()
        if runs:
            # Every owner side must satisfy its own limits; keep their distinct runs.
            clearances = (min(item["start_clearance"] for item in runs),
                          min(item["end_clearance"] for item in runs))
            remaining = tuple(value for item in runs for value in (item["start_clearance"], item["end_clearance"]))
        records.append(OpeningGeometry(
            opening.id, float(line.length), "vertical" if abs(line.coords[0][0] - line.coords[-1][0]) <= tolerance else "horizontal",
            owners, "shared" if len(opening.rooms) == 2 else "exterior" if len(opening.rooms) == 1 else "unassociated",
            tuple(runs), clearances, min(remaining) if remaining else None, remaining,
            min((max(0.0, item["run_end"] - item["run_start"] - line.length) for item in runs), default=0.0),
            opening.id in navigable_ids and opening.kind.value != "window" and opening.role.value != "vehicle_access",
        ))
    overlaps, spacing = [], []
    openings = tuple(candidate.openings)
    for index, left in enumerate(openings):
        for right in openings[index + 1:]:
            a, b = lines[left.id], lines[right.id]
            distance = float(a.distance(b))
            if a.intersects(b):
                overlaps.append((left.id, right.id, float(a.intersection(b).length)))
            elif left.kind.value == right.kind.value == "window" and set(left.rooms) == set(right.rooms):
                spacing.append((left.id, right.id, distance))
    return OpeningAnalysis(tuple(records), tuple(overlaps), tuple(spacing))
