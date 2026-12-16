from dataclasses import replace

from fpg_lab.core.serialization import to_jsonable
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec

from .configuration import EVALUATION_VERSION, OPENING_GENERATION_VERSION
from .openings import decode_opening_config
from .preprocessing import coverage_settings, hallway_widths
from .sizing import compile_profile, without_derived_fields


def validate_profile(payload, codec=None):
    codec = codec or CoreConfigCodec()
    local_sizing = "room_sizing" in payload.get("ma2", {})
    # Legacy profiles embedded in historical run snapshots still decode
    # exactly as before; only active profiles use the new source document.
    compiled = compile_profile(payload) if local_sizing else payload
    settings = coverage_settings(payload)
    validated = codec.validate_for_flow(compiled, "ma1")
    profiles = validated.config.floor_plan_solver
    widths = hallway_widths(profiles.initial)
    for profile in (profiles.initial, profiles.refinement_a, profiles.refinement_b):
        if hallway_widths(profile) != widths:
            raise ValueError("All M-A-2 stages must use the same hallway width limits")
        keys = {use.key for use in profile.hard_constraints}
        if not {"room_relations", "hallway_connectivity"} <= keys:
            raise ValueError("M-A-2 requires room relationships and hallway connectivity")
        if "fully_shared_wall" in keys:
            raise ValueError("M-A-2 shared-wall coverage is a soft constraint")
    normalized = {**validated.payload, "ma2": settings}
    if local_sizing:
        normalized["ma2"]["room_sizing"] = payload["ma2"]["room_sizing"]
        if "veranda_side_exposure" in payload["ma2"]:
            normalized["ma2"]["veranda_side_exposure"] = payload["ma2"]["veranda_side_exposure"]
        if "room_sizing_version" in payload["ma2"]:
            normalized["ma2"]["room_sizing_version"] = payload["ma2"]["room_sizing_version"]
        normalized = without_derived_fields(normalized)
    if "evaluation_version" in payload["ma2"]:
        evaluation_version = payload["ma2"]["evaluation_version"]
        if type(evaluation_version) is not int or evaluation_version not in (1, 2, EVALUATION_VERSION):
            raise ValueError("Unsupported M-A-2 evaluation version")
        normalized["ma2"]["evaluation_version"] = evaluation_version
        if not compiled["floor_plan_scoring"].get("critical_gates_only"):
            raise ValueError("M-A-2 architectural evaluation requires gate-only scoring")
    resolved = validated.config
    if "opening_generation" in payload["ma2"]:
        opening_config = decode_opening_config(payload["ma2"]["opening_generation"])
        # Keep the MA2 policy independent from shared Lab profiles.
        normalized["ma2"]["opening_generation"] = to_jsonable(opening_config)
        resolved = replace(resolved, openings=opening_config)
        version = payload["ma2"].get("opening_generation_version", 1)
        if type(version) is not int or version not in (1, 2, OPENING_GENERATION_VERSION):
            raise ValueError("Unsupported M-A-2 opening generation version")
        if version >= 2:
            normalized["ma2"]["opening_generation_version"] = version
            # Derive the geometry requirement from the configured front door.
            # Older snapshots intentionally retain the original 10-unit rule.
            main = opening_config.main_entrance_policy
            overlap = max(14, main.minimum_shared_wall,
                          main.door_width + 2 * main.minimum_clearance) if main else 14
            catalog = resolved.floor_plan_solver
            stages = {}
            for name in ("initial", "refinement_a", "refinement_b"):
                profile = getattr(catalog, name)
                stages[name] = replace(profile, hard_constraints=tuple(
                    replace(use, settings={**use.settings, "veranda_living_minimum_overlap": overlap})
                    if use.key == "room_relations" else use
                    for use in profile.hard_constraints
                ))
            resolved = replace(resolved, floor_plan_solver=replace(catalog, **stages))
    return replace(validated, config=resolved, payload=normalized,
                   config_hash=codec.hash_payload(normalized))


from dataclasses import replace
from math import isfinite
from random import SystemRandom
from time import perf_counter
from typing import Any, TypedDict

from fpg_core.domain import FloorPlanGenerationSpec, RoomType
from fpg_core.floor_plan_scoring import FloorPlanScoringInput, diagnose_skipped_evaluators
from fpg_core.floor_plan_solver import FloorPlanSolveRequest, SeedPolicy, SeedSource, generate_floor_plan
from pydantic import TypeAdapter

from fpg_lab.core.results import error_payload, result_document
from fpg_lab.core.serialization import to_jsonable
from fpg_lab.integrations.fpg_core.solver import refinement_profile

from .constraints import build_registry
from .preprocessing import coverage_settings, hallway_selection, prepare_input, with_coverage, with_hallway_length
from .openings import OPENING_STAGE
from .presets import validate_preset


from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter

class GenerationResult(TypedDict, total=False):
    status: str
    error: dict | None
    floor_plan: Any
    evaluation: Any
    evaluation_status: str | None
    opening_status: str | None
    opening_error: dict | None
    active_specification: Any
    attempts: list
    stages: list
    cases: list
    snapshot: dict
    preprocessing_duration_ms: int
    duration_ms: int


SPEC = TypeAdapter(FloorPlanGenerationSpec)
SEED_LIMIT = 2147483647

def effective_profiles(config, coverage, initial_time_limit=None, random_seed=None, selection=None,
                       refinement_choice="a"):
    if refinement_choice not in ("a", "b"):
        raise ValueError("Refinement profile must be a or b")
    initial = config.floor_plan_solver.initial
    initial = replace(initial, seed=SeedPolicy(source=SeedSource.NONE, apply_hints=False))
    initial = replace(initial, solver=replace(
        initial.solver,
        max_time_seconds=initial_time_limit if initial_time_limit is not None else initial.solver.max_time_seconds,
        random_seed=random_seed if random_seed is not None else initial.solver.random_seed,
    ))
    selected = getattr(config.floor_plan_solver, f"refinement_{refinement_choice}")
    refine = refinement_profile(replace(config, floor_plan_solver=replace(
        config.floor_plan_solver, refinement_a=selected)))
    if random_seed is not None:
        refine = replace(refine, solver=replace(refine.solver, random_seed=random_seed))
    if selection is not None:
        bounds = (selection["minimum"], selection["maximum"]) if selection["mode"] == "solver" else None
        initial = replace(initial, hallway_count_range=bounds)
        # Only older snapshots carry the enforced maximum_length field.
        # New selections carry reference_length instead, never a solver limit.
        initial = with_hallway_length(initial, selection.get("maximum_length"))
        refine = with_hallway_length(refine, selection.get("maximum_length"))
    return with_coverage(initial, coverage), with_coverage(refine, coverage)


def active_specification(spec, plan):
    """Remove inactive hallway candidates and references, retaining all other room IDs."""
    active_ids = {str(room.id) for room in plan.rooms}
    rooms = tuple(room for room in spec.rooms
                  if room.room_type is not RoomType.HALLWAY or str(room.id) in active_ids)
    retained = {str(room.id) for room in rooms}
    relations = []
    for relation in spec.room_relations:
        if str(relation.source_room_id) not in retained:
            continue
        targets = tuple(target for target in relation.target_room_ids if str(target) in retained)
        if targets:
            relations.append(replace(relation, target_room_ids=targets))
    return replace(spec, rooms=rooms, room_relations=tuple(relations))


def prepare_generation(request, configuration, hallway_mode="fixed", hallway_count=2, hallway_min=1, hallway_max=3,
            refinement_rounds=0, configuration_id=None, initial_time_limit=None,
            random_seed=None, retry_until_feasible=False, maximum_attempts=10, refinement_choice="a"):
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
    validated = validate_profile(configuration)
    config = validated.config
    seed = random_seed if random_seed is not None else config.floor_plan_solver.initial.solver.random_seed
    if seed is None:
        seed = SystemRandom().randrange(SEED_LIMIT)
    if not 0 <= seed < SEED_LIMIT:
        raise ValueError("Profile random seed must be a nonnegative 31-bit integer")
    count = hallway_selection(hallway_mode, hallway_count, hallway_min, hallway_max, seed)
    request = validate_preset(request)
    hall = validated.payload.get("ma2", {}).get("room_sizing", {}).get("special_rooms", {}).get("hallway", {})
    reference_length = hall.get("sizes", {}).get(request["size"], {}).get("maximum_length")
    selection = {"mode": hallway_mode, "fixed": hallway_count,
                 "minimum": hallway_min, "maximum": hallway_max,
                 "selected": None if hallway_mode == "solver" else count,
                 "candidate_count": count, "reference_length": reference_length}
    if reference_length is not None:
        reference_area = reference_length * hall["maximum_width"]
        selection.update(reference_area_per_hallway=reference_area,
                         reference_total_area=reference_area * count)
    preprocessing_started = perf_counter()
    requirements, spec, coverage, preprocessing = prepare_input(
        config, request, count, coverage_settings(validated.payload)
    )
    initial, refine = effective_profiles(config, coverage["minimum_ratio"], initial_time_limit, seed, selection, refinement_choice)
    return {
        "workflow_version": 2,
        "configuration_id": profile_id, "configuration": validated.payload,
        "configuration_hash": validated.config_hash, "core_version": validated.fpg_core_version,
        "refinement_rounds": refinement_rounds, "refinement_choice": refinement_choice,
        "initial_time_limit": initial_time_limit,
        "random_seed": seed, "retry_until_feasible": retry_until_feasible,
        "maximum_attempts": int(maximum_attempts) if retry_until_feasible else 1,
        "hallway_selection": selection,
        "coverage": coverage, "preprocessing": preprocessing,
        "preprocessing_duration_ms": int((perf_counter() - preprocessing_started) * 1000),
        "effective_solver": to_jsonable({"initial": initial, "refinement": refine}),
        "input": {"request": requirements, "specification": to_jsonable(spec),
                  "project_units_per_meter": validated.payload["project_units_per_meter"]},
    }



def execute_generation(snapshot, *, progress=None, collect_diagnostics=True, codec=None, adapter_factory=FpgCoreAdapter):
    codec = codec or CoreConfigCodec()
    def save(cases=None, status=None, error=None):
        if progress is not None:
            progress(cases=cases, status=status, error=error)
    plan = None
    cases: list[dict[str, Any]] = []
    stage = "setup"
    try:
        save(status="running")
        config = validate_profile(snapshot["configuration"], codec).config
        initial, refine = effective_profiles(
            config, snapshot["coverage"]["minimum_ratio"], snapshot["initial_time_limit"], snapshot["random_seed"],
            snapshot.get("hallway_selection"), snapshot.get("refinement_choice", "a"),
        )
        config = replace(config, floor_plan_solver=replace(
            config.floor_plan_solver, initial=initial, refinement_a=refine
        ))
        adapter = adapter_factory(config)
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
                    registry=registry, mode=adapter.execution_mode(debug=collect_diagnostics),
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
            candidate_spec = spec
            if initial.hallway_count_range is not None:
                spec = active_specification(candidate_spec, plan)
            case["selected_hallway_count"] = sum(r.room_type is RoomType.HALLWAY for r in plan.rooms)
            case["active_specification"] = to_jsonable(spec)
            save(cases)
            for index in range(snapshot["refinement_rounds"]):
                stage = f"refinement_{index + 1}"
                if index and "refinement_choice" not in snapshot:
                    # Historical snapshots used B's grid step after the first round.
                    refine = replace(refine, preparation=replace(
                        refine.preparation,
                        coordinate_step=config.floor_plan_solver.refinement_b.preparation.coordinate_step,
                    ))
                execution = record(
                    f"Refinement {index + 1}", generate_floor_plan,
                    FloorPlanSolveRequest(
                        specification=candidate_spec if refine.hallway_count_range is not None else spec,
                        config=refine, existing_floor_plan=plan,
                    ),
                    registry=registry, mode=adapter.execution_mode(debug=collect_diagnostics),
                )
                if execution.result.solved:
                    plan = execution.result.floor_plan
                    if refine.hallway_count_range is not None:
                        spec = active_specification(candidate_spec, plan)
                    case["selected_hallway_count"] = sum(r.room_type is RoomType.HALLWAY for r in plan.rooms)
                    case["active_specification"] = to_jsonable(spec)
                    save(cases)
            stage = "post_processing"
            execution = record(
                "Post-process", adapter.post_process_floor_plan, spec, plan,
                debug=collect_diagnostics,
            )
            if getattr(execution.result.status, "value", execution.result.status) != "success":
                raise RuntimeError(str(execution.result.failure))
            plan = execution.result.floor_plan
            case["scoring_basis"] = "geometry"
            # Historical snapshots may not have an opening profile.
            if config.openings is not None:
                stage = "openings"
                case["opening_status"] = "running"
                save(cases)
                begin = perf_counter()
                try:
                    openings = record(OPENING_STAGE, adapter.generate_floor_plan_openings, plan, debug=collect_diagnostics)
                    case["opening_status"] = getattr(openings.result.status, "value", openings.result.status)
                    if openings.result.solved and openings.result.floor_plan is not None:
                        plan = openings.result.floor_plan
                        case["scoring_basis"] = "openings"
                    else:
                        case["opening_error"] = {"message": openings.result.message}
                except InterruptedError:
                    raise
                except Exception as exc:
                    # A failed opening stage never discards the completed geometry.
                    case["opening_status"] = "error"
                    case["opening_error"] = error_payload(exc, stage=stage)
                    if not any(s["name"] == OPENING_STAGE for s in case["stages"]):
                        case["stages"].append({
                            "name": OPENING_STAGE,
                            "data": {"result": {"status": "error", "floor_plan": None,
                                                "message": str(exc)}, "details": None},
                            "duration_ms": int((perf_counter() - begin) * 1000),
                        })
                save(cases)
            stage = "evaluation"
            case["evaluation_status"] = "unavailable"
            if case["scoring_basis"] == "openings":
                case["evaluation_status"] = "running"
                save(cases)
                evaluation_start = perf_counter()
                try:
                    # Traffic and architectural scoring require actual openings.
                    scoring = codec.decode_floor_scoring(snapshot["configuration"]["floor_plan_scoring"])
                    score_adapter = adapter_factory(replace(config, floor_plan_scoring=scoring))
                    official = score_adapter.score_completed_floor_plan(plan, spec, debug=True)
                    case["scoring"] = result_document(official)
                    invalid = getattr(official.result, "passed_critical", None) is False
                    case["evaluation_status"] = "invalid" if invalid else "completed"
                    # A void can invalidate the score without making its room
                    # polygons unsafe to inspect. Never run quality diagnostics
                    # when geometry integrity itself failed.
                    if collect_diagnostics and invalid and official.details is not None and any(
                        row.evaluator_key == "geometry_integrity" and row.passed_threshold is True
                        for row in official.details.evaluator_results
                    ):
                        try:
                            case["evaluation_diagnostics"] = to_jsonable(
                                diagnose_skipped_evaluators(FloorPlanScoringInput(plan, spec, scoring), official)
                            )
                        except Exception as exc:
                            case["evaluation_diagnostic_error"] = error_payload(exc, stage=stage)
                except InterruptedError:
                    raise
                except Exception as exc:
                    case["evaluation_status"] = "error"
                    case["evaluation_error"] = error_payload(exc, stage=stage)
                finally:
                    case["evaluation_duration_ms"] = int((perf_counter() - evaluation_start) * 1000)
            case["status"] = "completed"
        except InterruptedError:
            case["status"] = "terminated"
            raise
        except Exception as exc:
            case["status"], case["error"] = "failed", error_payload(exc, stage=stage)
        finally:
            case["duration_ms"] = int((perf_counter() - started) * 1000)
        save(cases, case["status"], case["error"])
        return {"status": case["status"], "cases": cases, "error": case["error"], "floor_plan": plan, "evaluation": case["scoring"], "evaluation_status": case.get("evaluation_status"), "opening_status": case.get("opening_status"), "opening_error": case.get("opening_error"), "attempts": case["attempts"], "stages": case["stages"], "active_specification": case.get("active_specification")}
    except InterruptedError:
        return {"status": "terminated", "cases": cases, "error": None}
    except Exception as exc:
        return {"status": "failed", "cases": cases, "error": error_payload(exc, stage=stage)}


def generate(requirements, configuration, *, collect_diagnostics=False, progress=None, **settings):
    started = perf_counter()
    snapshot = prepare_generation(requirements, configuration, **settings)
    preprocessing_ms = snapshot["preprocessing_duration_ms"]
    result = execute_generation(snapshot, progress=progress, collect_diagnostics=collect_diagnostics)
    result.update(snapshot=snapshot, preprocessing_duration_ms=preprocessing_ms, duration_ms=int((perf_counter() - started) * 1000))
    return result
