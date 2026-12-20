"""Spatial measurements for the trial's shared candidate footprints."""

from math import ceil

from shapely.geometry import Point
from shapely.ops import unary_union

from .geometry import floor_shape
from .settings import read_settings


def lower_score(value, preferred, zero):
    return 100 * max(0.0, min(1.0, (zero - value) / (zero - preferred)))


def occupancy(spec, rooms, settings=None):
    config = (read_settings() if settings is None else settings)["occupancy"]
    floor = floor_shape(spec)
    scores = []
    details = []
    for room in rooms:
        others = unary_union([other.shape for other in rooms if other is not room])
        inside = room.shape.intersection(floor)
        overlap = inside.intersection(others).area / room.shape.area
        overflow = 1 - inside.area / room.shape.area
        score = 100 * max(0.0, 1 - config["overlap_multiplier"] * max(0, overlap-config["overlap_tolerance"])
                          - config["overflow_multiplier"] * max(0, overflow-config["overflow_tolerance"]))
        scores.append(score)
        details.append({"room_id": room.room_id, "overlap": overlap,
                        "overflow": overflow, "score": score})
    score = (config["mean_weight"] * sum(scores) / len(scores)
             + config["worst_weight"] * min(scores)) / (config["mean_weight"] + config["worst_weight"])
    return score, details


def distribution(rooms, settings=None):
    config = (read_settings() if settings is None else settings)["distribution"]
    spacing, max_samples = config["spacing"], config["max_samples"]
    occupied = unary_union([room.shape for room in rooms])
    x0, y0, x1, y1 = occupied.bounds
    nx = max(1, min(max_samples, ceil((x1 - x0) / spacing)))
    ny = max(1, min(max_samples, ceil((y1 - y0) / spacing)))
    distances = []
    for i in range(nx):
        for j in range(ny):
            point = Point(x0 + (i + .5) * (x1 - x0) / nx,
                          y0 + (j + .5) * (y1 - y0) / ny)
            distances.append(point.distance(occupied))
    diameter = 2 * max(distances)
    deep = sum(distance > config["deep_distance"] for distance in distances) / len(distances)
    score = (config["gap_weight"] * lower_score(diameter, config["gap_preferred"], config["gap_zero"])
             + config["deep_weight"] * lower_score(deep, 0, config["deep_ratio_zero"]))
    score /= config["gap_weight"] + config["deep_weight"]
    return score, {"maximum_gap_diameter": diameter, "deep_gap_ratio": deep}


def proximity(rooms, settings=None):
    rules = (read_settings() if settings is None else settings)["proximity"]
    details = []
    for rule in rules:
        source, target = rule["types"]
        preferred, zero, weight = rule["preferred"], rule["zero"], rule["weight"]
        if weight <= 0:
            continue
        first = next((r for r in rooms if r.room_type == source), None)
        matches = [r for r in rooms if r.room_type == target and r is not first]
        if first is None or not matches:
            continue
        if rule.get("mode", "one_to_one") == "one_to_one":
            matches = matches[:1]
        measurements = [{"target": second.room_id,
                         "distance": max(0, first.axis.distance(second.axis) - first.radius - second.radius)}
                        for second in matches]
        score = sum(lower_score(item["distance"], preferred, zero) for item in measurements) / len(measurements)
        details.append({"source": first.room_id, "targets": measurements, "weight": weight, "score": score})
    if not details:
        return None, details
    return (sum(item["weight"] * item["score"] for item in details)
            / sum(item["weight"] for item in details)), details
