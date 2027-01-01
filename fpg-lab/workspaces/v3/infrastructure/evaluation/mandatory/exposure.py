"""Mandatory exterior exposure and placement evaluation."""
from ..spatial_analysis.exposure import analyze_exposure
from .common import _finding, _rr


def evaluate_exposure(requirements, policy, valid, footprint, exposure_analysis=None):
    by_id = {}
    # Exposure is measured from actual exterior boundary spans, not the site's bounding box.
    failures = []
    front_failures = []
    req_by_id = {item.id: item for item in requirements.rooms}
    exposure_policy = policy.data["rules"]["exterior_exposure"]
    exposure_analysis = exposure_analysis or analyze_exposure(valid, footprint, requirements.front)
    type_threshold = {
        "bedroom": exposure_policy["bedroom_min_length"],
        "kitchen": exposure_policy["kitchen_min_length"],
        "bathroom": exposure_policy["bathroom_min_length"],
        "attached_bathroom": exposure_policy["attached_bathroom_min_length"],
    }
    type_threshold.update(exposure_policy.get("minimum_by_room_type", {}))
    for room_id, room in req_by_id.items():
        if room_id not in valid:
            continue
        measured = exposure_analysis[room_id]
        length = measured.longest_span
        threshold = type_threshold.get(room.type.value)
        if threshold is not None and length + 1e-8 < threshold:
            failures.append(_finding("EX-01", "EXTERIOR_EXPOSURE_TOO_SHORT", "Room lacks the minimum qualifying exterior wall span.", (room_id,), length, threshold, "project units"))
        front_length = dict(measured.directional).get(requirements.front, 0.0)
        if room.type.value in set(exposure_policy["front_prohibited_types"]) and front_length > 1e-8:
            front_failures.append(_finding("EX-02", "BATHROOM_FRONT_EXPOSURE", "Room has an exterior wall facing the trusted site front.", (room_id,), front_length, 0, "project units"))
    minimum_targets = [item for item in requirements.rooms if item.id in valid and item.type.value in type_threshold]
    by_id["EX-01"] = _rr("EX-01", failures, status="not_applicable" if not minimum_targets else None)
    restricted_targets = [item for item in requirements.rooms if item.type.value in set(exposure_policy["front_prohibited_types"])]
    by_id["EX-02"] = _rr("EX-02", front_failures, status="not_applicable" if not restricted_targets else None)
    return by_id
