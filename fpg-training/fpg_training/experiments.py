"""Build MA2 scenario catalogues and run reproducible baseline comparisons."""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.metadata
import json
import math
import random
import statistics
import sys
import time
import tomllib
from collections import Counter
from pathlib import Path

from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapterError
from fpg_lab.m_series.ma2 import execute_generation, prepare_generation

from fpg_core.floor_plan_preprocessing import FloorPlanPreprocessingError

from . import presentation
from .zone_hints import zone_hints

V2_SPLITS = ("train", "validation", "test")
V2_ACTION_DECODER = "zone-3x3-v1"


def baseline_strategies(catalogue):
    standard = ("none", "random", "grid")
    if catalogue.get("version") == 2:
        if catalogue.get("action_decoder_version") != V2_ACTION_DECODER:
            raise ValueError("Unsupported V2 action decoder")
        return (*standard, "zone_random")
    return standard


def candidate_pairs(scenario):
    explicit = scenario.get("candidate_pairs")
    if explicit is None:
        return [(ratio, area, None) for ratio in scenario["aspect_ratios"]
                for area in scenario["target_areas_m2"]]
    if set(explicit) != set(scenario["aspect_ratios"]):
        raise ValueError("Explicit pairs must cover the configured aspect ratios")
    pairs = [(ratio, area, split) for ratio, entries in explicit.items() for area, split in entries]
    if (not pairs or len({(ratio, area) for ratio, area, _ in pairs}) != len(pairs)
            or any(area not in scenario["target_areas_m2"] or split not in V2_SPLITS
                   for _, area, split in pairs)):
        raise ValueError("Explicit pairs must be unique, with configured areas and valid splits")
    return pairs


def load_inputs(config_path, state_path):
    with config_path.open("rb") as file:
        config = tomllib.load(file)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    scenario, solver = config["scenario"], config["solver"]
    preset = copy.deepcopy(state["presets"][scenario["preset"]])
    preset["size"] = scenario["size_category"]
    profile = copy.deepcopy(state["profiles"][scenario["solver_profile"]])
    units = profile["project_units_per_meter"]
    if not math.isfinite(units) or units <= 0:
        raise ValueError("project_units_per_meter must be positive and finite")
    preprocessing = profile["preprocessing"]
    preprocessing["required_area_buffer"] = scenario["required_area_buffer_m2"] * units**2
    preprocessing["floor_area_buffer"] = scenario["floor_area_buffer_m2"] * units**2
    rules = []
    for ratio in scenario["aspect_ratios"]:
        width_part, length_part = (float(part) for part in ratio.split(":"))
        if not all(math.isfinite(part) and part > 0 for part in (width_part, length_part)):
            raise ValueError(f"Invalid aspect ratio {ratio!r}")
        rules.append({"label": f"{ratio.split(':')[1]}:{ratio.split(':')[0]}",
                      "canonical_value": length_part / width_part})
    preprocessing["supported_aspect_ratios"] = rules
    initial = profile["floor_plan_solver"]["initial"]
    initial["solver"]["num_search_workers"] = solver["workers"]
    zoning = next(c for c in initial["hard_constraints"] if c["key"] == "room_zoning")
    zoning["settings"]["enabled"] = solver["zoning_enabled"]
    if solver["hallway_mode"] != "solver" or solver["retry_until_feasible"] or solver["max_attempts"] != 1:
        raise ValueError("Catalogue requires solver hallway mode and one attempt")
    if solver["refinement_rounds"] != 0:
        raise ValueError("Baselines require zero refinement rounds")
    areas = scenario["target_areas_m2"]
    minimum = scenario["minimum_area_m2"]
    if (not areas or not math.isfinite(minimum) or minimum <= 0
            or any(type(a) not in (int, float) or not math.isfinite(a) or a < minimum for a in areas)
            or any(type(scenario[key]) not in (int, float) or not math.isfinite(scenario[key]) or scenario[key] < 0
                   for key in ("required_area_buffer_m2", "floor_area_buffer_m2"))):
        raise ValueError("Areas must be finite, nonnegative and targets at least the minimum")
    if not 0 < scenario["min_area_retention"] <= 1 or not 0 <= scenario["max_aspect_error_fraction"] < 1:
        raise ValueError("Invalid retention or aspect error")
    if "candidate_pairs" in scenario:
        candidate_pairs(scenario)
        validation, test = scenario["validation_fraction"], scenario["test_fraction"]
        if not (0 < validation < 1 and 0 < test < 1 and validation + test < 1):
            raise ValueError("V2 fractions must leave room for all three splits")
        if type(scenario["allocation_seed"]) is not int or not solver["zoning_enabled"]:
            raise ValueError("V2 requires an integer allocation seed and enabled zoning")
        if not math.isfinite(solver["initial_time_limit"]) or solver["initial_time_limit"] <= 0:
            raise ValueError("V2 requires a positive finite solver time limit")
    elif not 0 < scenario["held_out_fraction"] < 1:
        raise ValueError("Invalid held-out fraction")
    rooms = preset["rooms"]
    ids = [r["id"] for r in rooms]
    if len(ids) != len(set(ids)) or any(r["room_type"] == "hallway" for r in rooms):
        raise ValueError("Preset must have unique IDs and no hallway rooms")
    return config, preset, profile


def settings(config, seed):
    solver = config["solver"]
    return dict(hallway_mode=solver["hallway_mode"], hallway_min=solver["hallway_min"],
                hallway_max=solver["hallway_max"], refinement_rounds=0,
                initial_time_limit=solver["initial_time_limit"], random_seed=seed,
                retry_until_feasible=False, maximum_attempts=1,
                configuration_id=config["scenario"]["solver_profile"])


def catalogue_normalization(rows):
    if not rows or any(type(r[axis]) not in (int, float) or not math.isfinite(r[axis]) or r[axis] <= 0
                       for r in rows for axis in ("width", "length")):
        raise ValueError("Catalogue contains invalid floor dimensions")
    values = {"axis": max(max(r["width"], r["length"]) for r in rows),
              "area": max(r["width"] * r["length"] for r in rows),
              "aspect": max(r["length"] / r["width"] for r in rows)}
    if any(not math.isfinite(value) or value <= 0 for value in values.values()):
        raise ValueError("Catalogue contains invalid floor dimensions")
    return values


def load_v1_reference(path, units):
    raw = path.read_bytes()
    reference = json.loads(raw)
    if reference.get("version") != 1 or reference["profile"]["project_units_per_meter"] != units:
        raise ValueError("V1 reference must be a version 1 catalogue in matching project units")
    expected = {(ratio, area) for ratio, area, _ in candidate_pairs(reference["config"]["scenario"])}
    rows = reference["scenarios"] + reference["rejected"]
    if (not reference["scenarios"] or len(rows) != len(expected)
            or {(row["ratio"], row["target_area_m2"]) for row in rows} != expected):
        raise ValueError("Supply the full V1 catalogue, with all accepted and rejected candidates")
    ids = {f"{row['width']}x{row['length']}" for row in reference["scenarios"]}
    if len(ids) != len(reference["scenarios"]) or ids != {row["id"] for row in reference["scenarios"]}:
        raise ValueError("V1 reference has inconsistent prepared floor IDs")
    return ids, {"filename": path.name, "sha256": hashlib.sha256(raw).hexdigest(), "prepared_count": len(ids)}


def allocate_v2(rows, scenario, v1_ids, units):
    """Keep provisional labels where possible while balancing actual floors."""
    rows.sort(key=lambda row: (hashlib.sha256(f"{scenario['allocation_seed']}:{row['id']}".encode()).digest(),
                               row["id"]))
    groups = {split: [] for split in V2_SPLITS}
    for row in rows:
        split = row["provisional_split"]
        groups["train" if split == "test" and row["id"] in v1_ids else split].append(row)
    targets = {split: round(len(rows) * scenario[f"{split}_fraction"]) for split in ("validation", "test")}
    targets["train"] = len(rows) - sum(targets.values())
    limits = dict(targets, test=min(targets["test"], sum(row["id"] not in v1_ids for row in rows)))
    limits["train"] += targets["test"] - limits["test"]

    def bands(row):
        ratio = row["width"] / row["length"]
        area = row["area"] / units**2
        return (("narrow" if ratio < 0.8 else "wide" if ratio > 1.25 else "balanced"),
                ("small" if area < 150 else "large" if area >= 175 else "mid"))

    def coverage(members):
        return {band for member in members for band in bands(member)}

    # Repair the eligibility-constrained split first so validation cannot take its last eligible floor.
    for destination in ("test", "validation", "train"):
        members = groups[destination]
        while len(members) < limits[destination]:
            choices = [(source, row) for source, group in groups.items() if len(group) > limits[source]
                       for row in group if destination != "test" or row["id"] not in v1_ids]
            if not choices and destination == "test":
                # An eligible floor in a full peer split needs a replacement from a surplus split.
                choices = [(source, row) for source, group in groups.items() if source != "test"
                           for row in group if row["id"] not in v1_ids]
            source, selected = max(choices, key=lambda item: (
                len(set(bands(item[1])) - coverage(members))
                - len(set(bands(item[1])) - coverage([row for row in groups[item[0]] if row is not item[1]])),
                item[1]["provisional_split"] == destination,
                -sum(bands(row) == bands(item[1]) for row in members),
            ))
            groups[source].remove(selected)
            members.append(selected)

    # ponytail: Local swaps improve marginal coverage. Revisit if larger catalogues need global stratification.
    while True:
        best_gain, best = 0, None
        for i, first in enumerate(V2_SPLITS):
            for second in V2_SPLITS[i + 1:]:
                left, right = groups[first], groups[second]
                before = len(coverage(left)) + len(coverage(right))
                if before == 12:
                    continue
                for a in left:
                    if second == "test" and a["id"] in v1_ids:
                        continue
                    for b in right:
                        gain = (len(coverage([r for r in left if r is not a] + [b]))
                                + len(coverage([r for r in right if r is not b] + [a])) - before)
                        if gain > best_gain:
                            best_gain, best = gain, (left, right, a, b)
        if best is None:
            break
        left, right, a, b = best
        left[left.index(a)], right[right.index(b)] = b, a

    for split, members in groups.items():
        for row in members:
            row["split"] = split
    counts = {split: len(group) for split, group in groups.items()}
    return {"seed": scenario["allocation_seed"], "target_counts": targets, "counts": counts,
            "count_deviations": {split: counts[split] - targets[split] for split in V2_SPLITS},
            "coverage": {split: dict(Counter(band for row in group for band in bands(row)))
                         for split, group in groups.items()},
            "moved": {row["id"]: [row["provisional_split"], row["split"]] for row in rows
                      if row["split"] != row["provisional_split"]},
            "v1_overlap_ids": sorted(row["id"] for row in rows if row["id"] in v1_ids),
            "test_v1_overlap_ids": sorted(row["id"] for row in groups["test"] if row["id"] in v1_ids)}


def prepare_candidates(config, preset, profile, pairs, progress=None):
    scenario = config["scenario"]
    accepted, rejected, seen = [], [], set()
    for ratio, target_area, provisional_split in pairs:
        parts = ratio.split(":")
        if len(parts) != 2:
            raise ValueError(f"Invalid aspect ratio {ratio!r}")
        width_part, length_part = map(float, parts)
        if not all(math.isfinite(x) and x > 0 for x in (width_part, length_part)):
            raise ValueError(f"Invalid aspect ratio {ratio!r}")
        area_units = target_area * profile["project_units_per_meter"] ** 2
        width = math.ceil(math.sqrt(area_units * width_part / length_part))
        length = math.ceil(area_units / width)
        request = copy.deepcopy(preset)
        request["floor_limits"] = {"max_width": width, "max_length": length}
        request["aspect_ratio"] = length_part / width_part
        row = {"request": request, "ratio": ratio, "requested_width": width,
               "requested_length": length, "target_area_m2": target_area}
        if provisional_split is not None:
            row["provisional_split"] = provisional_split
        try:
            snapshot = prepare_generation(request, profile, **settings(config, config["training"]["seed"]))
            floor = snapshot["input"]["specification"]["floor"]
            fw, fl = floor["width"], floor["length"]
            retention = fw * fl / (width * length)
            aspect_error = abs(fl / fw - length_part / width_part) / (length_part / width_part)
            row.update(width=fw, length=fl, area=fw * fl, area_retention=retention,
                       aspect_residual=abs(fl - fw * length_part / width_part),
                       aspect_error_fraction=aspect_error,
                       coverage=snapshot["coverage"])
            key = (fw, fl)
            if fw * fl < scenario["minimum_area_m2"] * profile["project_units_per_meter"] ** 2:
                row["reason"] = "below_experimental_minimum_area"
            elif retention < scenario["min_area_retention"]:
                row["reason"] = "area_retention_below_threshold"
            elif aspect_error > scenario["max_aspect_error_fraction"]:
                row["reason"] = "aspect_error_above_threshold"
            elif key in seen:
                row["reason"] = "duplicate_prepared_floor"
            else:
                seen.add(key)
                row["id"] = f"{fw}x{fl}"
                row["viability"] = "unverified"
                accepted.append(row)
                if progress:
                    progress(row, "accepted")
                continue
        except (ValueError, FloorPlanPreprocessingError) as exc:
            row["reason"] = f"preparation_failed: {exc}"
        except FpgCoreAdapterError as exc:
            if not isinstance(exc.__cause__, FloorPlanPreprocessingError):
                raise
            row["reason"] = f"preparation_failed: {exc.__cause__}"
        rejected.append(row)
        if progress:
            progress(row, "rejected")
    return accepted, rejected


def build_catalogue(config, preset, profile, progress=None, *, v1_reference=None):
    scenario = config["scenario"]
    v2 = "candidate_pairs" in scenario
    if v2 and v1_reference is None:
        raise ValueError("V2 requires the full V1 catalogue to check independent test dimensions")
    if v2:
        v1_ids, reference = load_v1_reference(v1_reference, profile["project_units_per_meter"])
    accepted, rejected = prepare_candidates(config, preset, profile, candidate_pairs(scenario), progress)
    if v2:
        allocation = allocate_v2(accepted, scenario, v1_ids, profile["project_units_per_meter"])
    else:
        # Stable seeded split by prepared floor, independent of input ordering.
        seed = config["training"]["seed"]
        accepted.sort(key=lambda row: hashlib.sha256(f"{seed}:{row['id']}".encode()).digest())
        if len(accepted) >= 2:
            held_out = max(1, min(len(accepted) - 1, round(len(accepted) * scenario["held_out_fraction"])))
            for index, row in enumerate(accepted):
                row["split"] = "held_out" if index < held_out else "train"
        else:
            for row in accepted:
                row["split"] = "train"
    catalogue = {"version": 2 if v2 else 1, "aspect_ratio_convention": "width:length", "config": config, "profile": profile,
            "python": sys.version,
            "versions": {name: importlib.metadata.version(name) for name in ("fpg-core", "fpg-lab", "fpg-training", "ortools")},
            "room_ids": [r["id"] for r in preset["rooms"]],
            "scenarios": accepted, "rejected": rejected}
    if v2:
        catalogue.update(action_decoder_version=V2_ACTION_DECODER, normalization=catalogue_normalization(accepted),
                         allocation=dict(allocation, v1_reference=reference))
    return catalogue


def freeze_v3(source, config_path, v1_reference=None):
    raw = source.read_bytes()
    catalogue = json.loads(raw)
    rows, config, profile = (catalogue[key] for key in ("scenarios", "config", "profile"))
    expected_counts = {"train": 22, "validation": 4, "test": 4}
    if (catalogue.get("version") != 2 or catalogue.get("v3") is not None
            or catalogue.get("action_decoder_version") != V2_ACTION_DECODER
            or Counter(row["split"] for row in rows) != expected_counts
            or len({(row["width"], row["length"]) for row in rows}) != len(rows)
            or catalogue["normalization"] != catalogue_normalization(rows)
            or config["solver"]["initial_time_limit"] != 15 or config["solver"]["workers"] != 2
            or profile["floor_plan_solver"]["initial"]["solver"]["num_search_workers"] != 2):
        raise ValueError("Supply the original 22/4/4 V2 training catalogue with the 15s, two-worker solver")
    with config_path.open("rb") as file:
        overrides = tomllib.load(file)
    for section in ("reward", "training"):
        config[section].update(overrides[section])
    metadata = {"source_catalogue": source.name, "source_sha256": hashlib.sha256(raw).hexdigest(),
                "test_set": "v2_regression"}
    if v1_reference is not None:
        _, reference = load_v1_reference(v1_reference, profile["project_units_per_meter"])
        if reference["sha256"] != catalogue["allocation"]["v1_reference"]["sha256"]:
            raise ValueError("Supply the exact full V1 reference recorded in the V2 allocation")
        historical = json.loads(v1_reference.read_bytes())
        used = {(row["width"], row["length"]) for prior in (catalogue, historical)
                for key in ("scenarios", "rejected") for row in prior[key] if "width" in row}
        pairs = [(ratio, area, "test") for ratio, area in overrides["test"]["candidates"]]
        retained = [row for row in rows if row["split"] != "test"]
        fresh, rejected = prepare_candidates(config, retained[0]["request"], profile, pairs)
        if (len(fresh) != 4 or rejected or any((row["width"], row["length"]) in used for row in fresh)
                or catalogue_normalization(retained + fresh) != catalogue["normalization"]):
            raise ValueError("Fresh test floors failed preparation, overlap or normalization checks; "
                             "omit --v1-reference to freeze the V2 regression test set")
        catalogue["scenarios"] = retained + [dict(row, split="test") for row in fresh]
        catalogue["allocation"] = {"counts": expected_counts, "v1_reference": reference}
        metadata["test_set"] = "fresh"
    catalogue["v3"] = metadata
    return catalogue


def hints(strategy, room_ids, floor, seed):
    if strategy == "none":
        return None
    rng = random.Random(seed)
    count = len(room_ids)
    columns = math.ceil(math.sqrt(count))
    rows = math.ceil(count / columns)
    result = {}
    for index, room_id in enumerate(room_ids):
        if strategy == "random":
            x, y = rng.random(), rng.random()
        elif strategy == "grid":
            x, y = (index % columns + 0.5) / columns, (index // columns + 0.5) / rows
        else:
            raise ValueError(f"Unknown baseline {strategy}")
        result[room_id] = (x * floor["width"], y * floor["length"])
    return result


def run_case(catalogue, row, seed, strategy):
    started = time.perf_counter()
    if strategy not in baseline_strategies(catalogue):
        raise ValueError(f"Unknown baseline {strategy!r} for this catalogue")
    snapshot = prepare_generation(row["request"], catalogue["profile"], **settings(catalogue["config"], seed))
    floor = snapshot["input"]["specification"]["floor"]
    if (floor["width"], floor["length"]) != (row["width"], row["length"]):
        raise ValueError(f"Prepared floor changed for {row['id']}")
    if strategy == "zone_random":
        rng = random.Random(seed)
        action = [2 * rng.random() - 1 for _ in range(2 * len(catalogue["room_ids"]))]
        points = zone_hints(snapshot, catalogue["room_ids"], action)
    else:
        points = hints(strategy, catalogue["room_ids"], floor, seed)
    result = execute_generation(snapshot, hint_points=points, collect_diagnostics=True)
    attempts = result.get("attempts", [])
    attempt = attempts[0] if attempts else {}
    details = attempt.get("details") or {}
    evaluation = (result.get("evaluation") or {}).get("result") or {}
    record = {"scenario_id": row["id"], "split": row["split"], "seed": seed,
            "strategy": strategy, "status": result.get("status"),
            "solver_status": attempt.get("status"), "attempt_count": len(attempts),
            "solver_duration_ms": attempt.get("duration_ms"),
            "first_feasible_seconds": details.get("first_feasible_seconds"),
            "evaluation_status": result.get("evaluation_status"),
            "passed_critical": evaluation.get("passed_critical"),
            "total_score": evaluation.get("total_score"),
            "opening_status": result.get("opening_status"),
            "error": result.get("error"), "evaluation_error": result.get("evaluation_error"),
            "opening_error": result.get("opening_error"),
            "elapsed_seconds": time.perf_counter() - started}
    if catalogue.get("version") == 2:
        record.update(action_decoder_version=catalogue["action_decoder_version"], hints=points)
    return record


def valid_attempt(record, split, decoder=None):
    status = record.get("solver_status")
    if (record.get("attempt_count") != 1 or record.get("split") != split
            or status not in ("feasible", "optimal", "unknown", "infeasible")
            or record.get("action_decoder_version") != decoder):
        return False
    if decoder is None:
        return True
    elapsed = record.get("elapsed_seconds")
    if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
        return False
    first, critical, score = (record.get(key) for key in ("first_feasible_seconds", "passed_critical", "total_score"))
    if status in ("unknown", "infeasible"):
        return first is None and critical is None and score is None
    return (type(first) in (int, float) and math.isfinite(first) and first >= 0
            and type(critical) is bool and record.get("evaluation_status") == ("completed" if critical else "invalid")
            and (not critical or (type(score) in (int, float) and math.isfinite(score) and 0 <= score <= 100)))


def summarize(records):
    output = {}
    for strategy in sorted({r["strategy"] for r in records}):
        rows = [r for r in records if r["strategy"] == strategy]
        times = sorted(r["first_feasible_seconds"] for r in rows if r["first_feasible_seconds"] is not None)
        valid_scores = [r["total_score"] for r in rows if r["passed_critical"] is True and isinstance(r["total_score"], (int, float))]
        output[strategy] = {"cases": len(rows),
            "feasible": sum(r["solver_status"] in ("feasible", "optimal") for r in rows),
            "unknown": sum(r["solver_status"] == "unknown" for r in rows),
            "infeasible": sum(r["solver_status"] == "infeasible" for r in rows),
            "model_invalid": sum(r["solver_status"] == "model_invalid" for r in rows),
            "no_solver_status": sum(r["solver_status"] is None for r in rows),
            "critical_pass": sum(r["passed_critical"] is True for r in rows),
            "errors": sum((r["error"] is not None and not (
                r["solver_status"] in ("unknown", "infeasible")
                and r["error"].get("stage") == "initial"
                and r["error"].get("type") == "RuntimeError"
                and r["error"].get("message", "").startswith(r["solver_status"] + ": ")))
                or r["evaluation_error"] is not None or r["opening_error"] is not None
                or ("action_decoder_version" in r and not valid_attempt(r, r["split"], V2_ACTION_DECODER))
                for r in rows),
            "mean_valid_score": statistics.mean(valid_scores) if valid_scores else None,
            "first_feasible_median_seconds": statistics.median(times) if times else None,
            "first_feasible_p95_seconds": times[math.ceil(.95 * len(times)) - 1] if times else None,
            "episode_seconds": sum(r["elapsed_seconds"] for r in rows),
            "episodes_per_hour": 3600 * len(rows) / sum(r["elapsed_seconds"] for r in rows) if sum(r["elapsed_seconds"] for r in rows) else None}
    return output


def write_json(path, data, *, exclusive=False):
    payload = json.dumps(data, indent=2, allow_nan=False) + "\n"
    with path.open("x" if exclusive else "w", encoding="utf-8") as file:
        file.write(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    catalogue_parser = sub.add_parser("catalogue")
    catalogue_parser.add_argument("--config", type=Path, default=Path("configs/default.toml"))
    catalogue_parser.add_argument("--state", type=Path, default=Path("../fpg-lab/fpg_lab/m_series/ma2/data/state.json"))
    catalogue_parser.add_argument("--output", type=Path, required=True)
    catalogue_parser.add_argument("--v1-reference", type=Path, help="Full V1 catalogue for the V2 test overlap check")
    rebudget = sub.add_parser("rebudget", help="Freeze a new V2 solver budget with identical scenario membership")
    rebudget.add_argument("--catalogue", type=Path, required=True)
    rebudget.add_argument("--output", type=Path, required=True)
    rebudget.add_argument("--initial-time-limit", type=int, choices=(10, 15, 20), required=True)
    v3_parser = sub.add_parser("freeze-v3", help="Freeze V3 using the catalogue saved by the V2 training run")
    v3_parser.add_argument("--catalogue", type=Path, required=True)
    v3_parser.add_argument("--config", type=Path, default=Path("configs/v3.toml"))
    v3_parser.add_argument("--output", type=Path, required=True)
    v3_parser.add_argument("--v1-reference", type=Path, help="Exact full V1 reference for fresh test dimensions")
    baseline = sub.add_parser("baselines")
    baseline.add_argument("--catalogue", type=Path, required=True)
    baseline.add_argument("--output", type=Path, required=True)
    baseline.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    baseline.add_argument("--split", choices=["all", "train", "held_out", "non_test", "validation"])
    baseline.add_argument("--scenario-ids", nargs="+", help="Run only these prepared floor IDs in the chosen split")
    args = parser.parse_args()
    if args.command == "freeze-v3":
        catalogue = freeze_v3(args.catalogue, args.config, args.v1_reference)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, catalogue, exclusive=True)
        test_ids = [row["id"] for row in catalogue["scenarios"] if row["split"] == "test"]
        print(f"Saved V3 catalogue: {args.output} | 22 train, 4 validation, 4 test "
              f"({catalogue['v3']['test_set']}: {', '.join(test_ids)})")
        return
    if args.command == "catalogue":
        config, preset, profile = load_inputs(args.config, args.state)
        if "candidate_pairs" in config["scenario"] and args.v1_reference is None:
            catalogue_parser.error("V2 requires --v1-reference pointing to the full V1 catalogue")
        if args.v1_reference is not None and not args.v1_reference.is_file():
            catalogue_parser.error(f"V1 reference does not exist: {args.v1_reference}")
        if args.output.exists():
            raise FileExistsError(f"Output already exists: {args.output}")
        presentation.solver_settings(config, profile)
        total = len(candidate_pairs(config["scenario"]))
        with presentation.Progress(total) as progress:
            def on_candidate(row, status):
                progress.update(f"{row['ratio']} {row['target_area_m2']} m2 {status}", progress.completed + 1)
            catalogue = build_catalogue(config, preset, profile, progress=on_candidate, v1_reference=args.v1_reference)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, catalogue, exclusive=True)
        presentation.table(("Ratio W:L", "Target m2", "Limits", "Prepared", "Result"), [
            (row["ratio"], row["target_area_m2"], f"{row['requested_width']}x{row['requested_length']}",
             f"{row['width']}x{row['length']}" if "width" in row else "-", row.get("reason", row.get("split")))
            for row in catalogue["scenarios"] + catalogue["rejected"]])
        print(f"Prepared {len(catalogue['scenarios'])} scenarios, rejected {len(catalogue['rejected'])}: {args.output}")
        if catalogue["version"] == 2:
            allocation = catalogue["allocation"]
            print(f"Actual splits {allocation['counts']}, targets {allocation['target_counts']}")
            print(f"V1 overlap among accepted floors: {len(allocation['v1_overlap_ids'])}; "
                  f"within test: {len(allocation['test_v1_overlap_ids'])}")
        return
    catalogue = json.loads(args.catalogue.read_text(encoding="utf-8"))
    v2 = catalogue.get("version") == 2
    strategies = baseline_strategies(catalogue)
    if args.command == "rebudget":
        if not v2:
            rebudget.error("An existing V2 catalogue is required")
        catalogue["config"]["solver"]["initial_time_limit"] = args.initial_time_limit
        for row in catalogue["scenarios"]:
            row["viability"] = "unverified"
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, catalogue, exclusive=True)
        print(f"Saved {args.initial_time_limit}s budget for the same {len(catalogue['scenarios'])} floors: {args.output}")
        return
    if any(seed < 0 or seed >= 2**31 - 1 for seed in args.seeds) or len(set(args.seeds)) != len(args.seeds):
        baseline.error("Seeds must be distinct integers from 0 through 2147483646")
    splits = ("non_test", "train", "validation") if v2 else ("all", "train", "held_out")
    split = args.split or splits[0]
    if split not in splits:
        baseline.error(f"Choose a split supported by this catalogue: {', '.join(splits)}")
    rows = [row for row in catalogue["scenarios"]
            if (row["split"] == split or split == "all"
                or (split == "non_test" and row["split"] in ("train", "validation")))]
    if args.scenario_ids:
        available = {row["id"]: row for row in rows}
        if len(set(args.scenario_ids)) != len(args.scenario_ids) or not set(args.scenario_ids) <= available.keys():
            baseline.error("Scenario IDs must be distinct and belong to the selected split")
        rows = [available[scenario_id] for scenario_id in args.scenario_ids]
    if not rows:
        parser.error("No scenarios match the requested split")
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "catalogue.json", catalogue)
    run = {"seeds": args.seeds, "split": split, "strategies": strategies,
           "scenario_ids": [row["id"] for row in rows], "catalogue_version": catalogue.get("version", 1),
           "action_decoder_version": catalogue.get("action_decoder_version")}
    started = time.perf_counter()
    records = []
    presentation.solver_settings(catalogue["config"], catalogue["profile"])
    solver = catalogue["config"]["solver"]
    workers = catalogue["profile"]["floor_plan_solver"]["initial"]["solver"]["num_search_workers"]
    context = f"| limit {solver['initial_time_limit']}s workers {workers}"
    write_json(args.output / "run.json", run)
    with (args.output / "results.jsonl").open("x", encoding="utf-8") as file, presentation.Progress(len(rows) * len(args.seeds) * len(strategies), context) as progress, presentation.quiet_expected_outcomes():
        for row in rows:
            for seed in args.seeds:
                for strategy in strategies:
                    progress.update(f"{row['id']} seed={seed} {strategy} running")
                    record = run_case(catalogue, row, seed, strategy)
                    file.write(json.dumps(record, allow_nan=False) + "\n")
                    file.flush()
                    records.append(record)
                    progress.update(f"{row['id']} seed={seed} {strategy}: {record['solver_status']}", len(records))
    write_json(args.output / "summary.json", {
        label: summarize([r for r in records if label == splits[0] or r["split"] == label])
        for label in splits
    })
    viability = {}
    for row in rows:
        outcomes = [r for r in records if r["scenario_id"] == row["id"]]
        viability[row["id"]] = "solved" if any(r["solver_status"] in ("feasible", "optimal") for r in outcomes) else "not_demonstrated"
    write_json(args.output / "viability.json", viability)
    verified = copy.deepcopy(catalogue)
    if v2:
        verified["scenarios"] = [dict(row, viability=viability.get(row["id"], row["viability"]))
                                 for row in catalogue["scenarios"]]
        write_json(args.output / "annotated-catalogue.json", verified)
    else:
        verified["scenarios"] = [dict(row, viability="solved") for row in rows if viability[row["id"]] == "solved"]
        write_json(args.output / "solved-catalogue.json", verified)
    elapsed = time.perf_counter() - started
    write_json(args.output / "run.json", dict(run, elapsed_seconds=elapsed, completed_attempts=len(records)))
    presentation.table(("Strategy", "Cases", "Feasible", "Critical pass", "Valid quality", "First median s", "Episode time s", "Errors"), [
        (name, result["cases"], result["feasible"], result["critical_pass"], result["mean_valid_score"],
         result["first_feasible_median_seconds"], round(result["episode_seconds"], 2), result["errors"])
        for name, result in summarize(records).items()])
    print(f"Saved {len(records)} attempts in {elapsed:.1f}s to {args.output}")


if __name__ == "__main__":
    main()
