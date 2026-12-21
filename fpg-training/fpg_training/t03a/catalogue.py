
"""Deterministic residential catalogue. Preparation does not solve layouts."""

from collections import Counter
from copy import deepcopy
from dataclasses import replace
from itertools import product
from math import ceil, sqrt
from random import Random

from .adapter import FpgCoreAdapterError

from .geometry import footprints, initial_candidate
from .preparation import Prepared, generation_profile, specification_identity, templates
from .preprocessing import coverage_settings, hallway_selection, prepare_input
from .settings import read_settings, system_settings

RATIOS = ((1, 1), (3, 4), (4, 3), (2, 3), (3, 2))
CONDITIONS = {"compact": 1.18, "moderate": 1.35, "spacious": 1.52}
MAX_ORDINARY_ROOMS = 12


def scenario_panel(scenarios, split, limit, *, excluded=()):
    """Balance families first, then cover floor ratios and space conditions."""
    groups = {}
    for scenario in scenarios:
        if scenario["split"] == split and scenario["id"] not in excluded:
            groups.setdefault(scenario["family"], []).append(scenario)
    panel, ratios, conditions = [], Counter(), Counter()
    while groups and (not limit or len(panel) < limit):
        for family, cases in list(groups.items()):
            case = min(cases, key=lambda s: (
                ratios[s["request"]["aspect_ratio"]] + conditions[s["condition"]],
                conditions[s["condition"]], ratios[s["request"]["aspect_ratio"]], s["id"],
            ))
            panel.append(case)
            ratios[case["request"]["aspect_ratio"]] += 1
            conditions[case["condition"]] += 1
            cases.remove(case)
            if not cases:
                del groups[family]
            if limit and len(panel) == limit:
                break
    return panel


def build_catalogue(seed=42, hallway_min=1, hallway_max=4):
    hallway_selection("solver", None, hallway_min, hallway_max, None)
    settings = read_settings()
    settings["hallway_count"] = {"min": hallway_min, "max": hallway_max}
    document = system_settings()
    profile = generation_profile(document)
    # T03-A's directional ratio list omits the reciprocal residential cases.
    config = profile.config
    ratio_rule = config.preprocessing.supported_aspect_ratios[0]
    config = replace(config, preprocessing=replace(config.preprocessing, supported_aspect_ratios=tuple(
        replace(ratio_rule, label=f"{length}:{width}", canonical_value=length / width)
        for width, length in RATIOS
    )))
    coverage = coverage_settings(profile.payload)
    source = templates()
    # Family identity is exact room-type inventory. All floor variants stay together.
    common = {r["room_type"]: r for r in source["Average"]["rooms"]}
    families = list(product((2, 3, 4, 5), (False, True), (False, True)))
    Random(seed).shuffle(families)
    scenarios = []
    for index, (bedrooms, garage, ensuite) in enumerate(families):
        split = "train" if index < 12 else "validation" if index < 14 else "test"
        family = f"b{bedrooms}-g{int(garage)}-e{int(ensuite)}"
        kinds = ["bathroom", "living_room", "kitchen", "dining_room", "veranda"]
        if garage:
            kinds.append("garage")
        rooms = [common[kind] for kind in kinds]
        rooms += [{"room_type": "bedroom", "id": f"bedroom_{n}", "name": f"Bedroom {n}"}
                  for n in range(1, bedrooms + 1)]
        if ensuite:
            rooms += [next(r for r in source["Full"]["rooms"] if r["room_type"] == "attached_bathroom")]
        request = {**source["Average"], "rooms": rooms,
                   "floor_limits": {"max_width": 500, "max_length": 500}, "aspect_ratio": "1:1"}
        _, reference, _, _ = prepare_input(config, request, hallway_max, coverage, debug=False)
        required = sum(r.size.min_area for r in reference.rooms)
        seen = set()
        for (width, length), (condition, factor) in product(RATIOS, CONDITIONS.items()):
            area = required * factor
            limits = {"max_width": ceil(sqrt(area * width / length)),
                      "max_length": ceil(sqrt(area * length / width))}
            request = {**request, "floor_limits": limits, "aspect_ratio": f"{length}:{width}"}
            choices = {}
            for count in range(hallway_min, hallway_max + 1):
                try:
                    _, spec, _, _ = prepare_input(config, request, count, coverage, debug=False)
                    prepared = Prepared(spec, "medium", specification_identity(spec, "medium", settings, document))
                    points = initial_candidate(prepared, settings)
                    shapes, shortfall = footprints(prepared, points, "medium", settings)
                    if shortfall or any(s.shape.is_empty for s in shapes):
                        raise ValueError("Floor cannot fit nominal minimum area")
                    choices[count] = prepared
                except (ValueError, FpgCoreAdapterError):
                    continue
            if not choices:
                continue
            dimensions = {(p.floor.width, p.floor.length) for p in choices.values()}
            if len(dimensions) != 1:
                raise ValueError(f"Hallway count changes floor dimensions for {family}: {request}")
            signature, = dimensions
            if signature in seen:
                continue
            seen.add(signature)
            scenarios.append({"id": f"{family}-{width}x{length}-{condition}", "family": family,
                              "split": split, "condition": condition, "request": deepcopy(request),
                              "choices": choices})
    counts = Counter(s["split"] for s in scenarios)
    if set(counts) != {"train", "validation", "test"}:
        raise ValueError(f"Catalogue has an empty split: {counts}")
    return settings, scenarios
