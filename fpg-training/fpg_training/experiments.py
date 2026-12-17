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
from pathlib import Path

from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapterError
from fpg_lab.m_series.ma2 import execute_generation, prepare_generation

from fpg_core.floor_plan_preprocessing import FloorPlanPreprocessingError

from . import presentation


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
    if (not 0 < scenario["min_area_retention"] <= 1
            or not 0 < scenario["held_out_fraction"] < 1
            or not 0 <= scenario["max_aspect_error_fraction"] < 1):
        raise ValueError("Invalid retention or held-out fraction")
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


def build_catalogue(config, preset, profile, progress=None):
    scenario = config["scenario"]
    accepted, rejected, seen = [], [], set()
    for ratio in scenario["aspect_ratios"]:
        parts = ratio.split(":")
        if len(parts) != 2:
            raise ValueError(f"Invalid aspect ratio {ratio!r}")
        width_part, length_part = map(float, parts)
        if not all(math.isfinite(x) and x > 0 for x in (width_part, length_part)):
            raise ValueError(f"Invalid aspect ratio {ratio!r}")
        for target_area in scenario["target_areas_m2"]:
            area_units = target_area * profile["project_units_per_meter"] ** 2
            width = math.ceil(math.sqrt(area_units * width_part / length_part))
            length = math.ceil(area_units / width)
            request = copy.deepcopy(preset)
            request["floor_limits"] = {"max_width": width, "max_length": length}
            request["aspect_ratio"] = length_part / width_part
            row = {"request": request, "ratio": ratio, "requested_width": width,
                   "requested_length": length, "target_area_m2": target_area}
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
    return {"version": 1, "aspect_ratio_convention": "width:length", "config": config, "profile": profile,
            "python": sys.version,
            "versions": {name: importlib.metadata.version(name) for name in ("fpg-core", "fpg-lab", "fpg-training", "ortools")},
            "room_ids": [r["id"] for r in preset["rooms"]],
            "scenarios": accepted, "rejected": rejected}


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
    snapshot = prepare_generation(row["request"], catalogue["profile"], **settings(catalogue["config"], seed))
    floor = snapshot["input"]["specification"]["floor"]
    if (floor["width"], floor["length"]) != (row["width"], row["length"]):
        raise ValueError(f"Prepared floor changed for {row['id']}")
    points = hints(strategy, catalogue["room_ids"], floor, seed)
    result = execute_generation(snapshot, hint_points=points, collect_diagnostics=True)
    attempts = result.get("attempts", [])
    attempt = attempts[0] if attempts else {}
    details = attempt.get("details") or {}
    evaluation = (result.get("evaluation") or {}).get("result") or {}
    return {"scenario_id": row["id"], "split": row["split"], "seed": seed,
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
                or r["evaluation_error"] is not None or r["opening_error"] is not None for r in rows),
            "mean_valid_score": statistics.mean(valid_scores) if valid_scores else None,
            "first_feasible_median_seconds": statistics.median(times) if times else None,
            "first_feasible_p95_seconds": times[math.ceil(.95 * len(times)) - 1] if times else None,
            "episode_seconds": sum(r["elapsed_seconds"] for r in rows),
            "episodes_per_hour": 3600 * len(rows) / sum(r["elapsed_seconds"] for r in rows) if sum(r["elapsed_seconds"] for r in rows) else None}
    return output


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    catalogue_parser = sub.add_parser("catalogue")
    catalogue_parser.add_argument("--config", type=Path, default=Path("configs/default.toml"))
    catalogue_parser.add_argument("--state", type=Path, default=Path("../fpg-lab/fpg_lab/m_series/ma2/data/state.json"))
    catalogue_parser.add_argument("--output", type=Path, required=True)
    baseline = sub.add_parser("baselines")
    baseline.add_argument("--catalogue", type=Path, required=True)
    baseline.add_argument("--output", type=Path, required=True)
    baseline.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    baseline.add_argument("--split", choices=["all", "train", "held_out"], default="all")
    args = parser.parse_args()
    if args.command == "catalogue":
        config, preset, profile = load_inputs(args.config, args.state)
        if args.output.exists():
            raise FileExistsError(f"Output already exists: {args.output}")
        presentation.solver_settings(config, profile)
        total = len(config["scenario"]["aspect_ratios"]) * len(config["scenario"]["target_areas_m2"])
        with presentation.Progress(total) as progress:
            def on_candidate(row, status):
                progress.update(f"{row['ratio']} {row['target_area_m2']} m2 {status}", progress.completed + 1)
            catalogue = build_catalogue(config, preset, profile, progress=on_candidate)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as file:
            json.dump(catalogue, file, indent=2, allow_nan=False)
            file.write("\n")
        presentation.table(("Ratio W:L", "Target m2", "Limits", "Prepared", "Result"), [
            (row["ratio"], row["target_area_m2"], f"{row['requested_width']}x{row['requested_length']}",
             f"{row['width']}x{row['length']}" if "width" in row else "-", row.get("reason", row.get("split")))
            for row in catalogue["scenarios"] + catalogue["rejected"]])
        print(f"Prepared {len(catalogue['scenarios'])} scenarios, rejected {len(catalogue['rejected'])}: {args.output}")
        return
    catalogue = json.loads(args.catalogue.read_text(encoding="utf-8"))
    if not args.seeds or any(seed < 0 or seed >= 2**31 for seed in args.seeds) or len(set(args.seeds)) != len(args.seeds):
        parser.error("Seeds must be distinct nonnegative 31-bit integers")
    rows = [row for row in catalogue["scenarios"] if args.split == "all" or row["split"] == args.split]
    if not rows:
        parser.error("No scenarios match the requested split")
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "catalogue.json", catalogue)
    write_json(args.output / "run.json", {"seeds": args.seeds, "split": args.split, "strategies": ["none", "random", "grid"]})
    records = []
    presentation.solver_settings(catalogue["config"], catalogue["profile"])
    solver = catalogue["config"]["solver"]
    workers = catalogue["profile"]["floor_plan_solver"]["initial"]["solver"]["num_search_workers"]
    context = f"| limit {solver['initial_time_limit']}s workers {workers}"
    with (args.output / "results.jsonl").open("x", encoding="utf-8") as file, presentation.Progress(len(rows) * len(args.seeds) * 3, context) as progress, presentation.quiet_expected_outcomes():
        for row in rows:
            for seed in args.seeds:
                for strategy in ("none", "random", "grid"):
                    progress.update(f"{row['id']} seed={seed} {strategy} running")
                    record = run_case(catalogue, row, seed, strategy)
                    file.write(json.dumps(record, allow_nan=False) + "\n")
                    file.flush()
                    records.append(record)
                    progress.update(f"{row['id']} seed={seed} {strategy}: {record['solver_status']}", len(records))
    write_json(args.output / "summary.json", {
        split: summarize([r for r in records if split == "all" or r["split"] == split])
        for split in ("all", "train", "held_out")
    })
    viability = {}
    for row in rows:
        outcomes = [r for r in records if r["scenario_id"] == row["id"]]
        viability[row["id"]] = "solved" if any(r["solver_status"] in ("feasible", "optimal") for r in outcomes) else "not_demonstrated"
    write_json(args.output / "viability.json", viability)
    verified = copy.deepcopy(catalogue)
    verified["scenarios"] = [dict(row, viability="solved") for row in rows if viability[row["id"]] == "solved"]
    write_json(args.output / "solved-catalogue.json", verified)
    presentation.table(("Strategy", "Cases", "Feasible", "Unknown", "Infeasible", "Errors"), [
        (name, result["cases"], result["feasible"], result["unknown"], result["infeasible"], result["errors"])
        for name, result in summarize(records).items()])
    print(f"Results saved to {args.output}")


if __name__ == "__main__":
    main()
