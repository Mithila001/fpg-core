"""Supervise a P02A process and persist its events in the Lab worker."""

import multiprocessing
from datetime import UTC
from time import monotonic

from sqlalchemy import select

from fpg_lab.core.results import error_payload
from fpg_lab.database.models import P02Attempt, P02Candidate, P02Run
from fpg_lab.database.models.common import utc_now
from fpg_lab.flows.p02a import compute


def run_p02a(database, run_id, adapter_factory=None):
    with database.session_factory() as session:
        run = session.get(P02Run, run_id)
        if run is None or run.status not in ("queued", "termination_requested"):
            return
        if run.status == "termination_requested":
            run.status, run.stop_reason, run.finished_at = (
                "terminated",
                "user_cancellation",
                utc_now(),
            )
            run.outcome = "no_floor_plan_found"
            session.commit()
            return
        start = monotonic()
        deadline = start + run.settings["time_limit_seconds"]
        run.status, run.started_at = "running", utc_now()
        created = (
            run.created_at.replace(tzinfo=UTC) if run.created_at.tzinfo is None else run.created_at
        )
        run.queue_seconds = max(0, (run.started_at - created).total_seconds())
        session.commit()
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe(duplex=False)
        process = ctx.Process(
            target=compute,
            args=(child, run.request, run.settings, run.system_configuration_snapshot, deadline, adapter_factory) if adapter_factory else (child, run.request, run.settings, run.system_configuration_snapshot, deadline),
            name="P02ACompute",
        )
        reason = None
        failure = None
        try:
            process.start()
            child.close()
            while True:
                session.refresh(run)
                pending = parent.poll(0)
                if run.status == "termination_requested" and not pending:
                    reason = "user_cancellation"
                    break
                if monotonic() >= deadline and not pending:
                    reason = "overall_time_limit_reached"
                    break
                if pending or parent.poll(min(0.2, max(0, deadline - monotonic()))):
                    try:
                        event = parent.recv()
                    except EOFError:
                        break
                    if event["at"] <= deadline:
                        kind = event["kind"]
                        if kind == "stage":
                            run.current_stage = event["stage"]
                        elif kind == "profiles":
                            run.effective_profiles = event["profiles"]
                        elif kind == "preprocessing":
                            run.preprocessing = event["data"]
                        elif kind == "candidate_start":
                            row = P02Candidate(
                                run_id=run_id,
                                number=event["number"],
                                status="running",
                                data={"raw": event["raw"]},
                            )
                            session.add(row)
                            run.candidate_count += 1
                        elif kind == "candidate":
                            row = session.scalar(
                                select(P02Candidate).where(
                                    P02Candidate.run_id == run_id,
                                    P02Candidate.number == event["number"],
                                )
                            )
                            if row is None:
                                row = P02Candidate(
                                    run_id=run_id,
                                    number=event["number"],
                                    status=event["status"],
                                    data={},
                                )
                                session.add(row)
                                run.candidate_count += 1
                            row.status, row.score, row.data = (
                                event["status"],
                                event["score"],
                                event["data"],
                            )
                            if row.status == "completed" and (
                                run.best_candidate_score is None
                                or row.score > run.best_candidate_score
                            ):
                                run.best_candidate_score = row.score
                        elif kind == "accepted":
                            row = session.scalar(
                                select(P02Candidate).where(
                                    P02Candidate.run_id == run_id,
                                    P02Candidate.number == event["candidate_no"],
                                )
                            )
                            row.acceptance_reason = event["reason"]
                        elif kind.startswith("attempt_"):
                            candidate = session.scalar(
                                select(P02Candidate).where(
                                    P02Candidate.run_id == run_id,
                                    P02Candidate.number == event["candidate_no"],
                                )
                            )
                            if kind == "attempt_start":
                                row = P02Attempt(
                                    candidate_id=candidate.id,
                                    number=event["number"],
                                    status="running",
                                    data={"seed": event["seed"], "stages": []},
                                )
                                session.add(row)
                                run.attempt_count += 1
                            else:
                                row = session.scalar(
                                    select(P02Attempt).where(
                                        P02Attempt.candidate_id == candidate.id,
                                        P02Attempt.number == event["number"],
                                    )
                                )
                                data = dict(row.data)
                                if kind == "attempt_stage":
                                    data["stages"] = [*data["stages"], event["stage"]]
                                elif kind == "attempt_done":
                                    row.status, row.score, row.passed_critical = (
                                        "completed",
                                        event["score"],
                                        event["passed"],
                                    )
                                    data.update(
                                        scoring=event["scoring"],
                                        scoring_duration_ms=event["scoring_duration_ms"],
                                        portable=event["portable"],
                                    )
                                    if event["best"]:
                                        run.best_floor_plan_score, run.best_attempt_id = (
                                            row.score,
                                            row.id,
                                        )
                                elif kind == "attempt_failed":
                                    row.status = "failed"
                                    data["error"] = event["error"]
                                    data["failed_stage_duration_ms"] = event["duration_ms"]
                                row.data = data
                        elif kind == "finished":
                            reason = (
                                "user_cancellation"
                                if run.status == "termination_requested"
                                else event["reason"]
                            )
                        elif kind == "failure":
                            reason, failure = "unexpected_execution_failure", event["error"]
                        session.commit()
                        if reason:
                            break
                elif not process.is_alive():
                    break
            if reason is None:
                reason = "unexpected_execution_failure"
                failure = {
                    "stage": run.current_stage,
                    "message": "P02A worker exited without a result.",
                }
        except Exception as exc:
            reason, failure = (
                "unexpected_execution_failure",
                error_payload(exc, stage="supervision"),
            )
            session.rollback()
        finally:
            computation_end = min(monotonic(), deadline)
            if process.is_alive():
                process.terminate()
            if process.pid is not None:
                process.join(timeout=2)
                if process.is_alive():
                    process.kill()
                    process.join()
            parent.close()
            child.close()
            session.refresh(run)
            for row in session.scalars(
                select(P02Candidate).where(
                    P02Candidate.run_id == run_id, P02Candidate.status == "running"
                )
            ):
                row.status = "interrupted"
                row.data = {**row.data, "error": {"stage": run.current_stage, "message": reason}}
            for row in session.scalars(
                select(P02Attempt)
                .join(P02Candidate)
                .where(P02Candidate.run_id == run_id, P02Attempt.status == "running")
            ):
                row.status = "interrupted"
                row.data = {**row.data, "error": {"stage": run.current_stage, "message": reason}}
            run.stop_reason = reason
            run.outcome = (
                "ideal_plan_found"
                if reason == "ideal_score_reached"
                else "best_plan_returned"
                if run.best_attempt_id is not None
                else "no_floor_plan_found"
            )
            run.status = (
                "terminated"
                if reason == "user_cancellation"
                else "failed"
                if failure
                else "completed"
            )
            run.error = failure
            run.finished_at = utc_now()
            run.compute_seconds = max(0, computation_end - start)
            run.shutdown_seconds = monotonic() - computation_end
            session.commit()
