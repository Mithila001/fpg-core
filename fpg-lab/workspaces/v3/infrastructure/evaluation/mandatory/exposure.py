"""Mandatory exterior exposure and placement evaluation."""
from ..spatial_analysis.geometry import _external_spans, _linear_length, _segments
from .common import _finding, _rr


def evaluate_exposure(requirements, policy, valid, footprint):
    by_id = {}
    # Exposure is measured from actual exterior boundary spans, not the site's bounding box.
    failures = []
    front_failures = []
    req_by_id = {item.id: item for item in requirements.rooms}
    exposure_policy = policy.data["rules"]["exterior_exposure"]
    type_threshold = {
        "bedroom": exposure_policy["bedroom_min_length"],
        "kitchen": exposure_policy["kitchen_min_length"],
        "bathroom": exposure_policy["bathroom_min_length"],
        "attached_bathroom": exposure_policy["attached_bathroom_min_length"],
    }
    for room_id, room in req_by_id.items():
        if room_id not in valid or room.type.value not in type_threshold:
            continue
        ext = _external_spans(room_id, valid)
        length = _linear_length(ext)
        threshold = type_threshold[room.type.value]
        if length + 1e-8 < threshold:
            failures.append(_finding("EX-01", "EXTERIOR_EXPOSURE_TOO_SHORT", "Room lacks the minimum qualifying exterior wall span.", (room_id,), length, threshold, "project units"))
        minx, miny, maxx, maxy = footprint.bounds
        front_segments = []
        for segment in _segments(valid[room_id]):
            if _linear_length(ext.intersection(segment)) <= 1e-8:
                continue
            x0, y0, x1, y1 = segment.bounds
            if requirements.front == "south" and abs(y0 - miny) < 1e-8 and abs(y1 - miny) < 1e-8:
                front_segments.append(segment)
            elif requirements.front == "north" and abs(y0 - maxy) < 1e-8 and abs(y1 - maxy) < 1e-8:
                front_segments.append(segment)
            elif requirements.front == "west" and abs(x0 - minx) < 1e-8 and abs(x1 - minx) < 1e-8:
                front_segments.append(segment)
            elif requirements.front == "east" and abs(x0 - maxx) < 1e-8 and abs(x1 - maxx) < 1e-8:
                front_segments.append(segment)
        if room.type.value in set(exposure_policy["front_prohibited_types"]) and sum(segment.length for segment in front_segments) > 1e-8:
            front_failures.append(_finding("EX-02", "BATHROOM_FRONT_EXPOSURE", "Bathroom has an exterior wall on the trusted front boundary.", (room_id,), sum(segment.length for segment in front_segments), 0, "project units"))
    by_id["EX-01"] = _rr("EX-01", failures)
    restricted_targets = [item for item in requirements.rooms if item.type.value in set(exposure_policy["front_prohibited_types"])]
    by_id["EX-02"] = _rr("EX-02", front_failures, status="not_applicable" if not restricted_targets else None)
    return by_id
