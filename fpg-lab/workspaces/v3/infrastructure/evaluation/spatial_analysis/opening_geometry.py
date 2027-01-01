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
    owner_wall_measurements: tuple[dict, ...]
    wall_measurement_complete: bool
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
        # Remove every other submitted opening from each continuous wall run so
        # this measure is the longest physical segment left on that owner wall.
        owner_measurements = []
        for run in runs:
            start, end = run["run_start"], run["run_end"]
            horizontal = abs(line.coords[0][1] - line.coords[-1][1]) <= tolerance
            axis = 0 if horizontal else 1
            fixed = line.coords[0][1 - axis]
            cuts = []
            for other in candidate.openings:
                if other.id == opening.id or run["room_id"] not in other.rooms:
                    continue
                coords = [(float(point.x), float(point.y)) for point in other.segment]
                if all(abs(point[1 - axis] - fixed) <= tolerance for point in coords):
                    lo, hi = sorted(point[axis] for point in coords)
                    if lo < end and hi > start:
                        cuts.append((max(start, lo), min(end, hi)))
            cuts.append(tuple(sorted((line.coords[0][axis], line.coords[-1][axis]))))
            cuts.sort()
            merged = []
            for lo, hi in cuts:
                if merged and lo <= merged[-1][1] + tolerance:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
                else:
                    merged.append((lo, hi))
            segments = []
            cursor = start
            for lo, hi in merged:
                if lo > cursor + tolerance:
                    segments.append(lo - cursor)
                cursor = max(cursor, hi)
            if end > cursor + tolerance:
                segments.append(end - cursor)
            owner_measurements.append({
                "room_id": run["room_id"],
                "start_clearance": run["start_clearance"],
                "end_clearance": run["end_clearance"],
                "total_remaining_wall_length": max(0.0, (end - start) - sum(hi - lo for lo, hi in merged)),
                "left_remaining_segment": run["start_clearance"],
                "right_remaining_segment": run["end_clearance"],
                "longest_remaining_contiguous_segment": max(segments, default=0.0),
            })
        records.append(OpeningGeometry(
            opening.id, float(line.length), "vertical" if abs(line.coords[0][0] - line.coords[-1][0]) <= tolerance else "horizontal",
            owners, "shared" if len(opening.rooms) == 2 else "exterior" if len(opening.rooms) == 1 else "unassociated",
            tuple(runs), clearances, min(remaining) if remaining else None, remaining,
            min((item["longest_remaining_contiguous_segment"] for item in owner_measurements), default=0.0),
            tuple(owner_measurements), not matched or len(runs) == len(owners) == len(opening.rooms),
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


def resolve_opening_policy(opening, room_by_id, policy):
    """Resolve the trusted threshold table used by every opening evaluator."""
    tables = policy.data["openings"]
    role_table = {
        "main_entrance": "main_entrance",
        "secondary_entrance": "secondary_entrance",
        "vehicle_access": "vehicle_access",
    }.get(opening.role.value)
    if role_table:
        return tables[role_table]
    if opening.kind.value == "window":
        base = tables["window"]
        owner_types = {room_by_id[owner].type.value for owner in opening.rooms if owner in room_by_id}
        # If policy defines different owner overrides, the strictest configured
        # threshold applies to the shared opening.
        overrides = [base[value] for value in owner_types if value in base]
        return {
            "min_width": max([base["min_width"], *(item.get("min_width", base["min_width"]) for item in overrides)]),
            "min_end_clearance": max([base["min_end_clearance"], *(item.get("min_end_clearance", base["min_end_clearance"]) for item in overrides)]),
        }
    if opening.kind.value == "passage":
        return tables["passage"]
    if opening.kind.value == "door":
        return tables["interior_door"]
    return None
