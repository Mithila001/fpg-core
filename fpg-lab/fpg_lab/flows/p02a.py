"""P02A computation; the parent process owns all database writes."""

import json
from dataclasses import replace
from time import monotonic

from fpg_core.domain import RoomType
from fpg_core.floor_plan_solver import FloorPlanSolveRequest, SeedSource, generate_floor_plan

from fpg_lab.core.results import error_payload, result_document
from fpg_lab.core.serialization import to_jsonable
from fpg_lab.flows.p01 import score_candidate, search_trial_document
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter, FpgCoreCandidateRejected
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec
from fpg_lab.integrations.fpg_core.solver import refinement_profile


def compute(connection, request, settings, snapshot, deadline, adapter_factory=FpgCoreAdapter):
    """One search session runs in one killable process, with incremental observations."""
    debug = settings["should_save"]
    current_stage = "preprocessing"
    stage_started = monotonic()

    def emit(kind, **data):
        connection.send({"kind": kind, "at": monotonic(), **to_jsonable(data)})

    def remaining(stage):
        nonlocal current_stage, stage_started
        current_stage = stage
        stage_started = monotonic()
        left = deadline - monotonic()
        if left <= 0:
            raise TimeoutError("Overall time limit reached")
        emit("stage", stage=stage)
        return left

    def timed(stage, function):
        remaining(stage)
        start = monotonic()
        value = function()
        elapsed = monotonic() - start
        if monotonic() >= deadline:
            raise TimeoutError("Overall time limit reached")
        return value, round(elapsed * 1000)

    try:
        config = CoreConfigCodec().decode_for_flow(snapshot, "p02a")
        if any(section is None for section in (
            config.preprocessing, config.floor_plan_scoring, config.floor_plan_solver, config.openings
        )):
            raise ValueError("P02A configuration is missing a required section")
        assert config.preprocessing is not None
        # Preserve explicitly requested sizes instead of applying the profile's
        # majority-size normalization to those room types.
        exclusions = set(config.preprocessing.size_normalization_exclusions)
        exclusions.update(
            RoomType(room["room_type"]) for room in request["rooms"] if room.get("requested_size")
        )
        config = replace(
            config,
            preprocessing=replace(
                config.preprocessing,
                size_normalization_exclusions=tuple(
                    sorted(exclusions, key=lambda item: item.value)
                ),
            ),
        )
        assert config.floor_plan_scoring is not None
        assert config.floor_plan_solver is not None
        assert config.openings is not None
        opening = config.openings
        scoring = config.floor_plan_scoring
        traffic = [r for r in scoring.evaluators if r.key == "floor_traffic_quality"]
        if len(traffic) != 1:
            raise ValueError(
                "The scoring profile must contain exactly one floor_traffic_quality evaluator"
            )
        scoring = replace(
            scoring,
            evaluators=tuple(
                replace(r, enabled=True) if r.key == "floor_traffic_quality" else r
                for r in scoring.evaluators
            ),
            groups=tuple(
                replace(g, enabled=True) if g.key == traffic[0].group_key else g
                for g in scoring.groups
            ),
        )
        config = replace(config, floor_plan_scoring=scoring)
        adapter = adapter_factory(config)
        assert config.floor_plan_solver is not None
        initial = config.floor_plan_solver.initial
        initial = replace(
            initial,
            seed=replace(
                initial.seed,
                source=SeedSource.CANDIDATE_HINTS,
                require_source=True,
                apply_hints=True,
            ),
        )
        refinement = refinement_profile(config)
        emit(
            "profiles",
            profiles={
                "initial": initial,
                "preprocessing": config.preprocessing,
                "refinement_a": refinement,
                "post_processing": config.post_processing,
                "openings": config.openings,
                "floor_plan_scoring": scoring,
            },
        )
        execution, _ = timed("preprocessing", lambda: adapter.preprocess(request, debug=True))
        prepared = execution.result
        emit("preprocessing", data=result_document(execution))
        search = adapter.create_candidate_search(prepared, trial_count=settings["trial_count"])
        attempted = set()
        valid = []
        best_score = None
        ideal = False

        def attempts(candidate_no, candidate, spec, key, reason):
            nonlocal best_score, ideal
            attempted.add(key)
            emit("accepted", candidate_no=candidate_no, reason=reason)
            for number in range(1, settings["attempts_per_candidate"] + 1):
                remaining("initial")
                base_seed = initial.solver.random_seed
                seed = (
                    (base_seed or 0)
                    + (candidate_no - 1) * settings["attempts_per_candidate"]
                    + number
                    - 1
                ) % 2147483647
                stages = []
                emit("attempt_start", candidate_no=candidate_no, number=number, seed=seed)
                try:

                    def solve(profile, *, plan=None, attempt_seed=seed):
                        left = remaining("initial" if plan is None else "refinement")
                        effective = replace(
                            profile,
                            solver=replace(
                                profile.solver,
                                max_time_seconds=min(profile.solver.max_time_seconds, left),
                                random_seed=attempt_seed,
                            ),
                        )
                        execution = generate_floor_plan(
                            FloorPlanSolveRequest(
                                specification=spec,
                                config=effective,
                                candidate_hints=adapter.candidate_hints(candidate)
                                if plan is None
                                else (),
                                existing_floor_plan=plan,
                            ),
                            mode=adapter.execution_mode(debug=debug),
                        )
                        return execution, effective

                    start = monotonic()
                    execution, effective = solve(initial)
                    if monotonic() >= deadline:
                        raise TimeoutError("Overall time limit reached")
                    stages.append(
                        {
                            "name": "initial",
                            "duration_ms": round((monotonic() - start) * 1000),
                            "data": result_document(execution),
                            "effective_config": to_jsonable(effective),
                        }
                    )
                    emit(
                        "attempt_stage", candidate_no=candidate_no, number=number, stage=stages[-1]
                    )
                    if not execution.result.solved or execution.result.floor_plan is None:
                        raise RuntimeError(str(execution.result.message))
                    plan = execution.result.floor_plan
                    for index in range(settings["refinement_rounds"]):
                        start = monotonic()
                        execution, effective = solve(refinement, plan=plan)
                        if monotonic() >= deadline:
                            raise TimeoutError("Overall time limit reached")
                        stages.append(
                            {
                                "name": f"refinement_{index + 1}",
                                "duration_ms": round((monotonic() - start) * 1000),
                                "data": result_document(execution),
                                "effective_config": to_jsonable(effective),
                            }
                        )
                        emit(
                            "attempt_stage",
                            candidate_no=candidate_no,
                            number=number,
                            stage=stages[-1],
                        )
                        if not execution.result.solved or execution.result.floor_plan is None:
                            raise RuntimeError(str(execution.result.message))
                        plan = execution.result.floor_plan
                    execution, duration = timed(
                        "post_processing",
                        lambda plan=plan, effective=effective: adapter.post_process_floor_plan(
                            spec, plan, solver_config=effective, debug=debug
                        ),
                    )
                    stages.append(
                        {
                            "name": "post_processing",
                            "duration_ms": duration,
                            "data": result_document(execution),
                        }
                    )
                    emit(
                        "attempt_stage", candidate_no=candidate_no, number=number, stage=stages[-1]
                    )
                    if (
                        getattr(execution.result.status, "value", execution.result.status)
                        != "success"
                    ):
                        raise RuntimeError(str(execution.result.failure))
                    plan = execution.result.floor_plan
                    left = remaining("openings")
                    adapter.core_config = replace(
                        adapter.core_config,
                        openings=replace(
                            opening,
                            solver=replace(
                                opening.solver,
                                max_time_seconds=min(opening.solver.max_time_seconds, left),
                            ),
                        ),
                    )
                    execution, duration = timed(
                        "openings",
                        lambda plan=plan: adapter.generate_floor_plan_openings(plan, debug=debug),
                    )
                    stages.append(
                        {
                            "name": "openings",
                            "duration_ms": duration,
                            "data": result_document(execution),
                            "effective_config": to_jsonable(adapter.core_config.openings),
                        }
                    )
                    emit(
                        "attempt_stage", candidate_no=candidate_no, number=number, stage=stages[-1]
                    )
                    if (
                        getattr(execution.result.status, "value", execution.result.status)
                        not in ("optimal", "feasible")
                        or execution.result.floor_plan is None
                    ):
                        raise RuntimeError(str(execution.result.message))
                    plan = execution.result.floor_plan
                    execution, duration = timed(
                        "scoring",
                        lambda plan=plan: adapter.score_completed_floor_plan(
                            plan, spec, debug=True
                        ),
                    )
                    score = float(execution.result.total_score)
                    passed = execution.result.passed_critical is True
                    portable = {
                        "schema": "fpg-floor-plan",
                        "version": 1,
                        "project_units_per_meter": snapshot["project_units_per_meter"],
                        "source": {
                            "experiment": "p02a",
                            "candidate": candidate_no,
                            "attempt": number,
                        },
                        "floor_plan": to_jsonable(plan),
                        "specification": to_jsonable(spec),
                    }
                    eligible = passed and (best_score is None or score > best_score)
                    emit(
                        "attempt_done",
                        candidate_no=candidate_no,
                        number=number,
                        score=score,
                        passed=passed,
                        best=eligible,
                        scoring=result_document(execution),
                        scoring_duration_ms=duration,
                        portable=portable,
                    )
                    if eligible:
                        best_score = score
                    if passed and score >= settings["ideal_floor_plan_score"]:
                        ideal = True
                        return
                except TimeoutError:
                    raise
                except Exception as exc:
                    emit(
                        "attempt_failed",
                        candidate_no=candidate_no,
                        number=number,
                        error=error_payload(exc, stage=current_stage),
                        duration_ms=round((monotonic() - stage_started) * 1000),
                    )

        while search.has_remaining_trials and not ideal:
            remaining("candidate_search")
            trial = None
            raw = circulation_data = None
            start = monotonic()
            try:
                trial = search.ask()
                raw = search_trial_document(trial)
                emit("candidate_start", number=trial.trial_no, raw=raw)
                remaining("candidate_circulation")
                circulation = adapter.run_circulation(
                    trial.candidate, prepared=prepared, debug=debug
                )
                circulation_data = result_document(circulation)
                remaining("candidate_specification")
                candidate = circulation.result.candidate
                spec = adapter.generation_specification_for_candidate(prepared, candidate)
                remaining("candidate_scoring")
                scoring_result, score = score_candidate(
                    adapter, prepared.generation_spec, circulation, debug=debug
                )
                if monotonic() >= deadline:
                    raise TimeoutError("Overall time limit reached")
                search.record_score(trial, score)
                key = json.dumps(
                    to_jsonable({"candidate": candidate, "specification": spec}),
                    sort_keys=True,
                    separators=(",", ":"),
                )
                data = {
                    "raw": raw,
                    "cleaned": to_jsonable(candidate),
                    "specification": to_jsonable(spec),
                    "circulation": circulation_data if debug else None,
                    "scoring": result_document(scoring_result) if debug else None,
                    "duration_ms": round((monotonic() - start) * 1000),
                }
                emit("candidate", number=trial.trial_no, status="completed", score=score, data=data)
                valid.append((score, trial.trial_no, candidate, spec, key))
            except TimeoutError:
                search.fail_pending()
                raise
            except FpgCoreCandidateRejected as exc:
                if trial is None:
                    raise
                search.record_score(trial, 0.0, usable=False)
                emit(
                    "candidate",
                    number=trial.trial_no,
                    status="rejected",
                    score=0,
                    data={
                        "raw": raw,
                        "circulation": circulation_data,
                        "error": error_payload(exc, stage=current_stage, rejected=True),
                    },
                )
                continue
            except Exception as exc:
                search.fail_pending()
                if trial is None:
                    raise
                emit(
                    "candidate",
                    number=trial.trial_no,
                    status="failed",
                    score=None,
                    data={
                        "raw": raw,
                        "circulation": circulation_data,
                        "error": error_payload(exc, stage=current_stage),
                    },
                )
                continue
            if score >= settings["ideal_candidate_score"] and key not in attempted:
                attempts(trial.trial_no, candidate, spec, key, "threshold")
        if not ideal:
            eligible = [item for item in valid if item[4] not in attempted]
            if eligible:
                _, number, candidate, spec, key = max(eligible, key=lambda item: item[0])
                attempts(number, candidate, spec, key, "fallback")
        emit("finished", reason="ideal_score_reached" if ideal else "candidate_trial_limit_reached")
    except TimeoutError:
        emit("finished", reason="overall_time_limit_reached")
    except Exception as exc:
        emit("failure", error=error_payload(exc, stage=current_stage))
    finally:
        connection.close()
