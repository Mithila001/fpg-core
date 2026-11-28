from dataclasses import dataclass

import pytest

from fpg_lab.flows import p02a
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter, FpgCoreCandidateRejected
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec
from scripts.run_experiment import sample_request

PLAN = {
    "boundary": {
        "points": [{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 10, "y": 10}, {"x": 0, "y": 10}]
    },
    "rooms": [
        {
            "id": "living_1",
            "name": "Living",
            "room_type": "living_room",
            "boundary": {
                "points": [
                    {"x": 0, "y": 0},
                    {"x": 10, "y": 0},
                    {"x": 10, "y": 10},
                    {"x": 0, "y": 10},
                ]
            },
        }
    ],
    "openings": [],
}


@dataclass
class Execution:
    result: object
    details: object = None


@dataclass
class Solved:
    solved: bool = True
    floor_plan: dict = None
    message: str = "solved"


@dataclass
class PostProcessed:
    status: str = "success"
    floor_plan: dict = None
    failure: str | None = None


@dataclass
class Opened:
    status: str = "optimal"
    floor_plan: dict = None
    message: str = "opened"


@dataclass
class Scored:
    total_score: float = 95
    passed_critical: bool = True


class RecordingAdapter(FpgCoreAdapter):
    reject = False

    def run_circulation(self, candidate, *, prepared, debug):
        if self.reject:
            raise FpgCoreCandidateRejected("blocked", cause_type="blocked")
        return super().run_circulation(candidate, prepared=prepared, debug=debug)

    def post_process_floor_plan(self, specification, floor_plan, *, solver_config, debug):
        return Execution(PostProcessed(floor_plan=PLAN))

    def generate_floor_plan_openings(self, floor_plan, *, debug):
        return Execution(Opened(floor_plan=PLAN))

    def score_completed_floor_plan(self, floor_plan, specification, *, debug):
        return Execution(Scored())


class Events:
    def __init__(self):
        self.items = []

    def send(self, event):
        self.items.append(event)

    def close(self):
        pass


@pytest.mark.parametrize(
    ("candidate_score", "threshold", "reason"), [(80, 70, "threshold"), (80, 90, "fallback")]
)
def test_one_search_session_accepts_or_falls_back(monkeypatch, candidate_score, threshold, reason):
    events = Events()
    monkeypatch.setattr(
        p02a, "score_candidate", lambda *args, **kwargs: (Scored(candidate_score), candidate_score)
    )
    monkeypatch.setattr(
        p02a, "generate_floor_plan", lambda *_args, **_kwargs: Execution(Solved(floor_plan=PLAN))
    )
    snapshot = CoreConfigCodec().default_configuration().payload
    p02a.compute(
        events,
        sample_request(),
        {
            "should_save": True,
            "trial_count": 1,
            "attempts_per_candidate": 1,
            "refinement_rounds": 1,
            "ideal_candidate_score": threshold,
            "ideal_floor_plan_score": 85,
        },
        snapshot,
        p02a.monotonic() + 60,
        RecordingAdapter,
    )
    kinds = [item["kind"] for item in events.items]
    assert kinds.count("candidate") == 1
    assert next(item for item in events.items if item["kind"] == "accepted")["reason"] == reason
    stages = [item["stage"]["name"] for item in events.items if item["kind"] == "attempt_stage"]
    assert stages == ["initial", "refinement_1", "post_processing", "openings"]
    assert next(item for item in events.items if item["kind"] == "attempt_done")["passed"]
    assert events.items[-1]["reason"] == "ideal_score_reached"


def test_rejected_candidate_is_recorded_without_generation(monkeypatch):
    events = Events()
    RecordingAdapter.reject = True
    try:
        p02a.compute(
            events,
            sample_request(),
            {
                "should_save": True,
                "trial_count": 1,
                "attempts_per_candidate": 1,
                "refinement_rounds": 0,
                "ideal_candidate_score": 70,
                "ideal_floor_plan_score": 85,
            },
            CoreConfigCodec().default_configuration().payload,
            p02a.monotonic() + 60,
            RecordingAdapter,
        )
    finally:
        RecordingAdapter.reject = False
    candidate = next(item for item in events.items if item["kind"] == "candidate")
    assert candidate["status"] == "rejected" and candidate["score"] == 0
    assert not any(item["kind"].startswith("attempt_") for item in events.items)
