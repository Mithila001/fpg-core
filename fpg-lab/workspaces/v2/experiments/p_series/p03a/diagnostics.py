"""Read solver outcomes and diagnose the exact stored, infeasible P-03-A stage."""
from dataclasses import replace

from fpg_core.domain import FloorPlan
from fpg_core.floor_plan_solver import FloorPlanSolveRequest, SolverStatus, analyze_infeasibility
from pydantic import TypeAdapter

from fpg_lab.foundation.serialization import to_jsonable

from .constraints import build_registry
from .flow import SEED_LIMIT, SPEC, active_specification, effective_profiles
from ..storage import ACTIVE

PLAN = TypeAdapter(FloorPlan)
STATUSES = {status.value for status in SolverStatus}


def solver_outcomes(case):
    """Ordered solver outcomes, including unsuccessful initial attempts."""
    if not case:
        return []
    outcomes = [
        {"stage": "Initial", "attempt": index, "status": attempt["status"],
         "duration_ms": attempt.get("duration_ms"), "seed": attempt.get("seed")}
        for index, attempt in enumerate(case.get("attempts", ()), 1)
        if attempt.get("status") in STATUSES
    ]
    for stage in case.get("stages", ()):
        name = stage["name"]
        if name != "Initial" and not name.startswith("Refinement "):
            continue
        if name == "Initial" and outcomes:
            continue
        result = stage["data"].get("result") or {}
        if result.get("status") in STATUSES:
            outcomes.append({"stage": name, "attempt": None, "status": result["status"],
                             "duration_ms": stage.get("duration_ms"), "seed": None})
    return outcomes


def diagnostic_target(record):
    """Only a terminal, proven-infeasible solver stage is eligible."""
    if (
        not record or record["status"] in ACTIVE
        or record["snapshot"].get("workflow_version") != 2
        or not record.get("cases")
    ):
        return None
    case = record["cases"][0]
    if case.get("status") != "failed":
        return None
    outcomes = solver_outcomes(case)
    if not outcomes or outcomes[-1]["status"] != SolverStatus.INFEASIBLE.value:
        return None
    target = outcomes[-1]
    expected_stage = ("initial" if target["stage"] == "Initial" else
                      target["stage"].lower().replace(" ", "_"))
    if (case.get("error") or {}).get("stage") != expected_stage:
        return None
    return target


def analyze_run(runtime, run_id, max_time_seconds):
    """Persist diagnostic results without modifying run status or snapshot."""
    record = runtime.store.read_run(run_id)
    target = diagnostic_target(record)
    if target is None:
        raise ValueError("Analysis requires a completed, proven-infeasible solver stage")
    snapshot = record["snapshot"]
    config = runtime.validate_profile(snapshot["configuration"]).config
    initial, refinement = effective_profiles(
        config, snapshot["coverage"]["minimum_ratio"],
        snapshot["initial_time_limit"], snapshot["random_seed"], snapshot.get("hallway_selection"),
        snapshot.get("refinement_choice", "a"),
    )
    spec = SPEC.validate_python(snapshot["input"]["specification"])
    if target["stage"] == "Initial":
        seed = target["seed"]
        if seed is None:
            seed = (snapshot["random_seed"] + (target["attempt"] or 1) - 1) % SEED_LIMIT
        profile = replace(initial, solver=replace(initial.solver, random_seed=seed))
        request = FloorPlanSolveRequest(specification=spec, config=profile)
    else:
        if target["stage"] != "Refinement 1" and "refinement_choice" not in snapshot:
            refinement = replace(refinement, preparation=replace(
                refinement.preparation,
                coordinate_step=config.floor_plan_solver.refinement_b.preparation.coordinate_step,
            ))
        stages = record["cases"][0]["stages"]
        index = next(i for i, stage in enumerate(stages) if stage["name"] == target["stage"])
        if index == 0:
            raise ValueError("The failed refinement has no preceding seed stage")
        previous = stages[index - 1]["data"].get("result") or {}
        if previous.get("status") not in ("feasible", "optimal") or not previous.get("floor_plan"):
            raise ValueError("The failed refinement's seed floor plan is unavailable")
        plan = PLAN.validate_python(previous["floor_plan"])
        if initial.hallway_count_range is not None and refinement.hallway_count_range is None:
            spec = active_specification(spec, plan)
        request = FloorPlanSolveRequest(specification=spec, config=refinement, existing_floor_plan=plan)

    result = analyze_infeasibility(
        request, registry=build_registry(), max_time_seconds=max_time_seconds,
    )
    document = {"stage": target["stage"], "attempt": target["attempt"],
                "max_time_seconds": max_time_seconds, "result": to_jsonable(result)}
    runtime.store.update_run(run_id, infeasibility_analysis=document)
    return document
