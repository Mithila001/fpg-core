"""Run repeatable comparisons using the evaluated T03-A specification."""
import asyncio
from copy import deepcopy
from threading import Event
from math import isfinite
from statistics import mean, median, stdev
from time import perf_counter

from fpg_lab.foundation.serialization import to_jsonable
from fpg_lab.experiments.m_series.ma2.pipeline import SEED_LIMIT, execute_generation
from fpg_lab.experiments.m_series.ma2.preprocessing import coverage_settings

from .preparation import generation_profile, specification_identity
from .settings import system_settings
from .storage import append_case, begin_comparison, save_comparison

MODES = {
    "Baseline": (False, False),
    "Zoning Only": (False, True),
    "Hint Guided": (True, False),
    "Hint Guided + Zoning": (True, True),
}


def prepare_experiment(saved, settings, options):
    document = system_settings()
    if saved["specification_id"] != specification_identity(saved["specification"], saved["size"], settings, document):
        raise ValueError("Configuration changed. Evaluate the arrangement again.")
    counts = options["counts"]
    if set(counts) != set(MODES) or any(type(n) is not int or not 0 <= n <= 100 for n in counts.values()) or not sum(counts.values()):
        raise ValueError("Select at least one mode with 1–100 runs.")
    seed, limit, workers, rounds = (options[k] for k in ("seed", "time_limit", "workers", "refinement_rounds"))
    if type(seed) is not int or not 0 <= seed < SEED_LIMIT or seed + max(counts.values()) > SEED_LIMIT:
        raise ValueError("Seed sequence exceeds the supported range.")
    if type(limit) not in (int, float) or not isfinite(limit) or not 0 < limit <= 3600:
        raise ValueError("Solver time limit must be between 0 and 3600 seconds.")
    if type(workers) is not int or not 0 <= workers <= 256 or type(rounds) is not int or not 0 <= rounds <= 5:
        raise ValueError("Invalid worker count or refinement rounds.")
    if options["refinement_choice"] not in ("a", "b"):
        raise ValueError("Select refinement A or B.")
    profile = generation_profile(document)
    if not any(c["key"] == "room_zoning" and c["settings"].get("enabled", True)
               for c in document["floor_plan_solver"]["initial"]["hard_constraints"]):
        raise ValueError("The T03-A initial solver must enable room zoning for comparison.")
    return {"evaluation": deepcopy(saved), "settings": deepcopy(settings), "system": document,
            "configuration": profile.payload, "options": deepcopy(options), "runs": [], "status": "ready"}


def run_one(experiment, mode, index, cancel_event=None):
    options = experiment["options"]
    hints_enabled, zoning_enabled = MODES[mode]
    configuration = deepcopy(experiment["configuration"])
    for stage in configuration["floor_plan_solver"].values():
        stage["solver"]["num_search_workers"] = options["workers"]
        if not zoning_enabled:
            stage["hard_constraints"] = [c for c in stage["hard_constraints"] if c["key"] != "room_zoning"]
    if not hints_enabled:
        configuration["floor_plan_solver"]["initial"]["seed"].update(
            source="none", require_source=False, apply_hints=False,
        )
    saved = experiment["evaluation"]
    snapshot = {
        "configuration": configuration, "input": {"specification": saved["specification"]},
        "coverage": {"minimum_ratio": coverage_settings(configuration)["minimum_coverage_ratio"]},
        "initial_time_limit": options["time_limit"], "random_seed": options["seed"] + index,
        "hallway_selection": {"mode": "fixed"}, "maximum_attempts": 1,
        "refinement_rounds": options["refinement_rounds"], "refinement_choice": options["refinement_choice"],
    }
    hints = {p["room_id"]: [p["x"], p["y"]] for p in saved["points"]} if hints_enabled else None
    started = perf_counter()
    outcome = execute_generation(snapshot, hint_points=hints, collect_diagnostics=True, cancel_event=cancel_event)
    return {"mode": mode, "index": index + 1, "seed": options["seed"] + index,
            "duration": perf_counter() - started, "outcome": to_jsonable(outcome),
            "configuration": to_jsonable(snapshot), "hints": hints}


def aggregate(runs):
    total = len(runs)
    outcomes = [r["outcome"] for r in runs]
    attempts = [o.get("attempts", []) for o in outcomes]
    feasible = sum(bool(a and a[-1].get("status") in ("feasible", "optimal")) for a in attempts)
    completed = sum(o.get("status") == "completed" for o in outcomes)
    scored = [(o.get("evaluation") or {}).get("result") or {} for o in outcomes]
    valid = sum(s.get("passed_critical") is True for s in scored)
    scores = [s["total_score"] for s in scored if isinstance(s.get("total_score"), (int, float))]
    durations = [r["duration"] for r in runs]
    first = [a[-1]["details"]["first_feasible_seconds"] for a in attempts
             if a and a[-1].get("status") in ("feasible", "optimal")
             and isinstance(a[-1].get("details"), dict)
             and isinstance(a[-1]["details"].get("first_feasible_seconds"), (int, float))]
    return {"attempted": total, "feasible": feasible, "completed": completed, "valid": valid,
            "feasibility_rate": feasible / total if total else None,
            "completion_rate": completed / total if total else None,
            "valid_rate": valid / total if total else None,
            "score_count": len(scores), "score_mean": mean(scores) if scores else None,
            "score_median": median(scores) if scores else None, "score_min": min(scores) if scores else None,
            "score_max": max(scores) if scores else None, "score_stddev": stdev(scores) if len(scores) > 1 else None,
            "first_mean": mean(first) if first else None, "first_median": median(first) if first else None,
            "duration_mean": mean(durations) if durations else None,
            "duration_median": median(durations) if durations else None}


# Live cancellation and progress stay in the Lab process.
JOBS = {}


async def execute_experiment(tab_id, tab_storage, experiment):
    cancel = Event()
    job = {"experiment": experiment, "cancel": cancel, "current": None, "started": perf_counter()}
    JOBS[tab_id] = job
    started = perf_counter()
    experiment["status"] = "running"
    path = None
    try:
        path = await asyncio.to_thread(begin_comparison, experiment)
        for mode, count in experiment["options"]["counts"].items():
            for index in range(count):
                if cancel.is_set():
                    break
                job["current"] = f"{mode} - Run {index + 1}"
                row = await asyncio.to_thread(run_one, experiment, mode, index, cancel)
                summary = await asyncio.to_thread(append_case, path, len(experiment["runs"]), row)
                experiment["runs"].append(summary)
                experiment["duration"] = perf_counter() - started
                await asyncio.to_thread(save_comparison, path, experiment)
            if cancel.is_set():
                break
        experiment["status"] = "cancelled" if cancel.is_set() else "completed"
    except Exception as exc:
        experiment["status"] = "failed"
        experiment["error"] = str(exc)
    finally:
        experiment["duration"] = perf_counter() - started
        job["current"] = None
        try:
            if path is not None:
                await asyncio.to_thread(save_comparison, path, experiment)
        finally:
            tab_storage["t03a_comparison"] = {
                key: value for key, value in experiment.items()
                if key not in ("configuration", "settings", "system")
            }
            JOBS.pop(tab_id, None)
