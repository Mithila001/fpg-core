"""Candidate evaluation for the MAP-Elites trial."""

from dataclasses import dataclass, field
from time import monotonic
from typing import Any

from fpg_lab.foundation.results import error_payload
from fpg_lab.foundation.core_integration.adapter import FpgCoreCandidateRejected

from .diversity import measure


@dataclass
class Evaluation:
    evaluation_id: int
    vector: list[float] | None
    raw: Any
    refined: Any = None
    circulation: Any = None
    specification: Any = None
    scoring: Any = None
    score: float | None = None
    measures: Any = None
    usable: bool = False
    error: Any = None
    timings: dict = field(default_factory=dict)
    repairs: int = 0
    raw_hallway_count: int = 0
    retained_hallway_count: int | None = None


def evaluate(
    adapter, prepared, raw, evaluation_id, *, vector=None, repairs=0, debug=False, stop=None
):
    from fpg_core.domain import RoomType

    record = Evaluation(
        evaluation_id,
        vector,
        raw,
        repairs=repairs,
        raw_hallway_count=len({p.room_id for p in raw.points if p.room_type is RoomType.HALLWAY}),
    )
    stage = "circulation"
    started = monotonic()

    def check():
        reason = stop() if stop else None
        if reason:
            record.error = {"stage": stage, "interrupted": True, "message": reason}
        return bool(reason)

    try:
        circulation = adapter.run_circulation(raw, prepared=prepared, debug=debug)
        record.timings[stage] = monotonic() - started
        record.circulation = circulation
        record.refined = circulation.result.candidate
        record.retained_hallway_count = len(
            {p.room_id for p in record.refined.points if p.room_type is RoomType.HALLWAY}
        )
        stage = "specification"
        if check():
            return record
        started = monotonic()
        record.specification = adapter.generation_specification_for_candidate(
            prepared, record.refined
        )
        record.timings[stage] = monotonic() - started
        stage = "scoring"
        if check():
            return record
        started = monotonic()
        record.scoring = adapter.score_candidate(prepared.generation_spec, circulation, debug=debug)
        record.timings[stage] = monotonic() - started
        record.score = adapter.final_score(record.scoring)
        if not record.scoring.passed_critical_checks:
            record.error = {
                "stage": stage,
                "rejected": True,
                "message": record.scoring.stop_reason or "Critical check failed",
            }
            return record
        if not 0 <= record.score <= 100:
            raise ValueError("Candidate score outside the expected 0..100 range")
        stage = "diversity"
        if check():
            return record
        started = monotonic()
        record.measures = measure(prepared, record.refined)
        record.timings[stage] = monotonic() - started
        record.usable = True
    except FpgCoreCandidateRejected as exc:
        record.timings[stage] = monotonic() - started
        record.error = error_payload(exc, stage=stage, rejected=True)
    except Exception as exc:
        record.timings[stage] = monotonic() - started
        record.error = error_payload(exc, stage=stage)
    return record
