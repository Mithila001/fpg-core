"""Summarize all completed, matched experiments without hiding target misses.

This script does not solve models. Run after quality_analysis.py to include its
independent geometry diagnostics. Recorded wall times are machine-specific.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
EPS = 1e-7


def filename(value):
    return str(value).replace("\\", "/").rsplit("/", 1)[-1] if value else None


def key(record):
    args = record["arguments"]
    return (filename(args.get("snapshot")) or args.get("preset"),
            args["seed"], args["workers"], args["seconds"],
            filename(args.get("refine_from")))


def at_target(record, target):
    return next((row["seconds"] for row in record["incumbents"]
                 if target is not None and row["objective"] <= target + EPS), None)


def main():
    records, hashes = {}, {}
    for path in sorted((HERE / "runs").glob("*/result.json")):
        record = json.loads(path.read_text())
        if record["arguments"].get("pin_result"):
            continue
        records[path.parent.name] = record
        hashes[str(path.relative_to(HERE))] = hashlib.sha256(path.read_bytes()).hexdigest()
    notes = json.loads((HERE / "measurement_notes.json").read_text())
    excluded = {item["id"] for item in notes["measurement_exclusions"]}
    controls = {}
    for name, record in records.items():
        if record["arguments"]["variant"] == "baseline" and name not in excluded:
            if key(record) not in controls or name.startswith("repeat_"):
                controls[key(record)] = name
    quality_path = HERE / "quality_component_analysis.json"
    quality = json.loads(quality_path.read_text())["geometry_checks"] if quality_path.exists() else {}
    rows, unpaired = [], []
    for name, record in records.items():
        if record["arguments"]["variant"] == "baseline" or name in excluded:
            continue
        control_name = controls.get(key(record))
        if not control_name:
            unpaired.append(name)
            continue
        control = records[control_name]
        for field in ("snapshot_sha256", "specification_sha256", "effective_profile"):
            assert record[field] == control[field], (name, field)
        target = control.get("objective")
        value = record.get("objective")
        target_seconds = at_target(record, target)
        control_seconds = at_target(control, target)
        phase = ("area_adaptive_confirmation" if name.startswith(("additional_", "area_confirm_")) else
                 "area_two_workers" if name.startswith("area_w2_") else
                 "area_refinement" if name.startswith("area_refine_") else
                 "confirmation" if name.startswith("confirm_") else
                 "two_workers" if name.startswith("w2_") else
                 "refinement" if record["arguments"].get("refine_from") else "development")
        result = ("both_unsolved" if value is None and target is None else
                  "failure" if value is None else
                  "rescued" if target is None else
                  "better" if value < target - EPS else
                  "worse" if value > target + EPS else "equal")
        geometry = quality.get(name)
        control_geometry = quality.get(control_name)
        rows.append({
            "id": name, "control": control_name, "phase": phase,
            "case": filename(record["arguments"].get("snapshot")),
            "seed": record["arguments"]["seed"], "workers": record["arguments"]["workers"],
            "budget_seconds": record["arguments"]["seconds"],
            "variant": record["arguments"]["variant"], "status": record["status"],
            "control_status": control["status"], "fixed_budget_result": result,
            "control_objective": target, "candidate_objective": value,
            "control_first_feasible_seconds": control.get("first_feasible_seconds"),
            "candidate_first_feasible_seconds": record.get("first_feasible_seconds"),
            "control_time_to_common_target_seconds": control_seconds,
            "candidate_time_to_common_target_seconds": target_seconds,
            "common_target_speedup_when_met": (control_seconds / target_seconds
                if target_seconds and control_seconds else None),
            "control_variables": control["variables"], "candidate_variables": record["variables"],
            "control_constraints": control["constraints"], "candidate_constraints": record["constraints"],
            "control_peak_rss_mib": control.get("peak_rss_mib"),
            "candidate_peak_rss_mib": record.get("peak_rss_mib"),
            "control_actual_solve_seconds": control["solve_seconds"],
            "candidate_actual_solve_seconds": record["solve_seconds"],
            "control_cpu_seconds": control["cpu_seconds"],
            "candidate_cpu_seconds": record["cpu_seconds"],
            "control_build_seconds": control["build_seconds"],
            "candidate_build_seconds": record["build_seconds"],
            "control_prepare_seconds": control["prepare_seconds"],
            "candidate_prepare_seconds": record["prepare_seconds"],
            "candidate_front_exposed_bathrooms": (geometry["bathrooms_with_any_front_visibility"] if geometry else None),
            "control_front_exposed_bathrooms": (control_geometry["bathrooms_with_any_front_visibility"] if control_geometry else None),
        })
    groups = defaultdict(list)
    for row in rows:
        groups[row["phase"], row["variant"]].append(row)
    aggregate = []
    for (phase, variant), values in sorted(groups.items()):
        ratios = [row["common_target_speedup_when_met"] for row in values
                  if row["common_target_speedup_when_met"] is not None]
        aggregate.append({
            "phase": phase, "variant": variant, "pairs": len(values),
            "fixed_budget_results": dict(Counter(row["fixed_budget_result"] for row in values)),
            "common_target_met": len(ratios), "common_target_missed": len(values) - len(ratios),
            "caution": "Read target hits and misses together; actual configured solve limits are unchanged. No hit-only aggregate speedup is reported.",
        })
    expected = {}
    for name in ("confirmation_manifest.json", "transfer_manifest.json", "additional_manifest.json",
                 "area_followup_manifest.json"):
        path = HERE / name
        if path.exists():
            entries = json.loads(path.read_text())
            expected[name] = {"expected": len(entries),
                              "missing": [row["id"] for row in entries if row["id"] not in records]}
    results = {
        "scope": "Fixed-budget MA1 CP-SAT model comparisons only; not full application wall time or architectural quality.",
        "source_commit": "8ca1cbf3c6b677981b59ee9d41060836133bcee6",
        "records": len(records), "status_counts": dict(Counter(r["status"] for r in records.values())),
        "total_measured_native_solve_seconds": sum(r["solve_seconds"] for r in records.values()),
        "measured_variant_count_excluding_baseline": len({r["arguments"]["variant"] for r in records.values()} - {"baseline"}),
        "expected_batches": expected, "excluded_from_comparisons": sorted(excluded),
        "unpaired_candidate_records": unpaired, "aggregate": aggregate,
        "comparisons": rows, "source_result_sha256": hashes,
    }
    (HERE / "results_summary.json").write_text(json.dumps(results, indent=2) + "\n")
    with (HERE / "results_summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({key: results[key] for key in (
        "records", "status_counts", "total_measured_native_solve_seconds",
        "expected_batches", "aggregate")}, indent=2))


if __name__ == "__main__":
    main()
