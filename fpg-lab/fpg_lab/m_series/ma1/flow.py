"""Hint-free solver orchestration for M-A-1, with immutable JSON input snapshots."""
from dataclasses import replace
from math import isfinite
from random import SystemRandom
from time import perf_counter
from typing import Any

from fpg_core.domain import FloorPlanGenerationSpec
from fpg_core.floor_plan_solver import FloorPlanSolveRequest, SeedPolicy, SeedSource, generate_floor_plan
from pydantic import TypeAdapter

from fpg_lab.core.results import error_payload, result_document
from fpg_lab.core.serialization import to_jsonable
from fpg_lab.integrations.fpg_core.solver import refinement_profile

from .constraints import build_registry
from .post_processing import protection_profile, validate_special_shapes
from .preprocessing import coverage_settings, hallway_selection, prepare_input, with_coverage

SPEC = TypeAdapter(FloorPlanGenerationSpec)
SEED_LIMIT = 2147483647


def effective_profiles(config, coverage, initial_time_limit=None, random_seed=None):
    initial = config.floor_plan_solver.initial
    initial = replace(initial, seed=SeedPolicy(source=SeedSource.NONE, apply_hints=False))
    initial = replace(initial, solver=replace(
        initial.solver,
        max_time_seconds=initial_time_limit if initial_time_limit is not None else initial.solver.max_time_seconds,
        random_seed=random_seed if random_seed is not None else initial.solver.random_seed,
    ))
    refine = refinement_profile(config)
    if random_seed is not None:
        refine = replace(refine, solver=replace(refine.solver, random_seed=random_seed))
    return with_coverage(initial, coverage), with_coverage(refine, coverage)


def prepare(runtime, request, hallway_mode="fixed", hallway_count=2, hallway_min=1, hallway_max=3,
            refinement_rounds=0, configuration_id=None, initial_time_limit=None,
            random_seed=None, retry_until_feasible=False, maximum_attempts=10):
    if type(refinement_rounds) is not int or not 0 <= refinement_rounds <= 5:
        raise ValueError("Refinement stage count must be an integer from 0 to 5")
    if initial_time_limit is not None and (
        type(initial_time_limit) not in (int, float) or not isfinite(initial_time_limit)
        or initial_time_limit <= 0
    ):
        raise ValueError("Initial time limit must be positive and finite")
    if random_seed is not None and (type(random_seed) is not int or not 0 <= random_seed < SEED_LIMIT):
        raise ValueError("Random seed must be a nonnegative 31-bit integer")
    if type(retry_until_feasible) is not bool:
        raise ValueError("Retry until feasible must be a boolean")
    if retry_until_feasible and (
        type(maximum_attempts) not in (int, float) or not isfinite(maximum_attempts)
        or maximum_attempts < 1 or maximum_attempts % 1
    ):
        raise ValueError("Maximum attempts must be a positive integer")
    profile_id = configuration_id or "research-default"
    validated = runtime.validate_profile(runtime.store.profile(profile_id))
    config = validated.config
    seed = random_seed if random_seed is not None else config.floor_plan_solver.initial.solver.random_seed
    if seed is None:
        seed = SystemRandom().randrange(SEED_LIMIT)
    if not 0 <= seed < SEED_LIMIT:
        raise ValueError("Profile random seed must be a nonnegative 31-bit integer")
    count = hallway_selection(hallway_mode, hallway_count, hallway_min, hallway_max, seed)
    requirements, spec, coverage, preprocessing = prepare_input(
        config, request, count, coverage_settings(validated.payload)
    )
    initial, refine = effective_profiles(config, coverage["minimum_ratio"], initial_time_limit, seed)
    return {
        "workflow_version": 2,
        "configuration_id": profile_id, "configuration": validated.payload,
        "configuration_hash": validated.config_hash, "core_version": validated.fpg_core_version,
        "refinement_rounds": refinement_rounds, "initial_time_limit": initial_time_limit,
        "random_seed": seed, "retry_until_feasible": retry_until_feasible,
        "maximum_attempts": int(maximum_attempts) if retry_until_feasible else 1,
        "hallway_selection": {"mode": hallway_mode, "fixed": hallway_count,
                              "minimum": hallway_min, "maximum": hallway_max, "selected": count},
        "coverage": coverage, "preprocessing": preprocessing,
        "effective_solver": to_jsonable({"initial": initial, "refinement": refine}),
        "input": {"request": requirements, "specification": to_jsonable(spec),
                  "project_units_per_meter": validated.payload["project_units_per_meter"]},
    }


def start(runtime, *args, **kwargs):
    return _queue_snapshot(runtime, prepare(runtime, *args, **kwargs))


def retry(runtime, run_id):
    snapshot = runtime.store.read_run(run_id)["snapshot"]
    if snapshot.get("workflow_version") != 2:
        raise ValueError("Legacy hint-map runs are read-only. Start a new requirements-based run.")
    runtime.validate_profile(snapshot["configuration"])
    SPEC.validate_python(snapshot["input"]["specification"])
    return _queue_snapshot(runtime, snapshot)


def _queue_snapshot(runtime, snapshot):
    run_id = runtime.store.create_run(snapshot)
    try:
        runtime.submit(execute, runtime, run_id)
    except Exception as exc:
        runtime.store.update_run(run_id, status="failed", error=error_payload(exc, stage="job_submission"))
        raise
    return run_id


def execute(runtime, run_id):
    def save(cases=None, status=None, error=None):
        changes = {}
        if cases is not None:
            changes["cases"] = to_jsonable(cases)
        if status:
            changes["status"] = status
        if error:
            changes["error"] = error
        runtime.store.update_run(run_id, check_stop=True, **changes)

    cases: list[dict[str, Any]] = []
    stage = "setup"
    try:
        snapshot = runtime.store.read_run(run_id)["snapshot"]
        save(status="running")
        config = runtime.validate_profile(snapshot["configuration"]).config
        initial, refine = effective_profiles(
            config, snapshot["coverage"]["minimum_ratio"], snapshot["initial_time_limit"], snapshot["random_seed"]
        )
        config = replace(config, floor_plan_solver=replace(
            config.floor_plan_solver, initial=initial, refinement_a=refine
        ))
        adapter = runtime.adapter_factory(config)
        registry = build_registry()
        spec = SPEC.validate_python(snapshot["input"]["specification"])
        case = {"name": "Generation", "status": "running", "stages": [], "scoring": None,
                "error": None, "attempts": []}
        cases.append(case)
        started = perf_counter()

        def record(label, action, *args, **kwargs):
            save(cases)
            begin = perf_counter()
            result = action(*args, **kwargs)
            case["stages"].append({"name": label, "data": result_document(result),
                                   "duration_ms": int((perf_counter() - begin) * 1000)})
            save(cases)
            return result

        try:
            stage = "initial"
            for attempt in range(1, snapshot["maximum_attempts"] + 1):
                case["current_attempt"] = attempt
                attempt_config = replace(initial, solver=replace(
                    initial.solver, random_seed=(snapshot["random_seed"] + attempt - 1) % SEED_LIMIT
                ))
                save(cases)
                begin = perf_counter()
                execution = generate_floor_plan(
                    FloorPlanSolveRequest(specification=spec, config=attempt_config),
                    registry=registry, mode=adapter.execution_mode(debug=True),
                )
                elapsed = int((perf_counter() - begin) * 1000)
                status = getattr(execution.result.status, "value", execution.result.status)
                case["attempts"].append({"seed": attempt_config.solver.random_seed,
                                         "status": status, "duration_ms": elapsed,
                                         "details": result_document(execution).get("details")})
                if execution.result.solved:
                    case["stages"].append({"name": "Initial", "data": result_document(execution),
                                           "duration_ms": elapsed})
                    save(cases)
                    break
                if status in ("infeasible", "model_invalid"):
                    break
            case.pop("current_attempt", None)
            if not execution.result.solved:
                raise RuntimeError(f"{status}: {execution.result.message}")
            plan = execution.result.floor_plan
            for index in range(snapshot["refinement_rounds"]):
                stage = f"refinement_{index + 1}"
                execution = record(
                    f"Refinement {index + 1}", generate_floor_plan,
                    FloorPlanSolveRequest(specification=spec, config=refine, existing_floor_plan=plan),
                    registry=registry, mode=adapter.execution_mode(debug=True),
                )
                if not execution.result.solved:
                    raise RuntimeError(f"{execution.result.status.value}: {execution.result.message}")
                plan = execution.result.floor_plan
            stage = "post_processing"
            last_profile = refine if snapshot["refinement_rounds"] else attempt_config
            execution = record(
                "Post-process", adapter.post_process_floor_plan, spec, plan,
                solver_config=protection_profile(last_profile, plan), debug=True,
            )
            if getattr(execution.result.status, "value", execution.result.status) != "success":
                raise RuntimeError(str(execution.result.failure))
            validate_special_shapes(execution.result.floor_plan, last_profile)
            stage = "scoring"
            save(cases)
            case["scoring"] = result_document(adapter.score_completed_floor_plan(
                execution.result.floor_plan, spec, debug=True
            ))
            case["status"] = "completed"
        except InterruptedError:
            case["status"] = "terminated"
            raise
        except Exception as exc:
            case["status"], case["error"] = "failed", error_payload(exc, stage=stage)
        finally:
            case["duration_ms"] = int((perf_counter() - started) * 1000)
        save(cases, case["status"], case["error"])
    except InterruptedError:
        runtime.store.update_run(run_id, status="terminated", cases=to_jsonable(cases))
    except Exception as exc:
        runtime.store.update_run(run_id, status="failed", cases=to_jsonable(cases),
                                 error=error_payload(exc, stage=stage))
