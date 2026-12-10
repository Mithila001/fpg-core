"""Exercise the copied solver orchestration without a database or expensive solver."""
from dataclasses import dataclass
from time import monotonic, sleep

from fpg_lab.m_series.ma1 import flow, hint_maps
from fpg_lab.m_series.ma1.export import export_stage
from fpg_lab.m_series.ma1.runtime import Runtime


@dataclass
class Result:
    solved: bool = True
    status: str = "success"
    floor_plan: dict | None = None
    total_score: float = 90


@dataclass
class Execution:
    result: Result


class Adapter:
    def __init__(self, config):
        self.config = config

    def execution_mode(self, **_):
        return None

    def refine_floor_plan(self, *_, **__):
        return Execution(Result(floor_plan={"rooms": []}))

    def post_process_floor_plan(self, *_, **__):
        return Execution(Result(floor_plan={"rooms": []}))

    def score_completed_floor_plan(self, *_, **__):
        return Execution(Result())


def wait(runtime, run_id):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        record = runtime.store.read_run(run_id)
        if record["status"] not in ("queued", "running"):
            return record
        sleep(0.02)
    raise AssertionError("Run did not finish")


def test_pipeline_retry_and_export(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(hint_maps, "validate_editor_document", lambda _: None)
    monkeypatch.setattr(flow, "validate_export", lambda _: None)
    monkeypatch.setattr(flow, "candidate_hints", lambda _: ())
    monkeypatch.setattr(flow, "FloorPlanSolveRequest", lambda **kwargs: kwargs)
    monkeypatch.setattr(flow, "generate_floor_plan", lambda request, **_:
                        calls.append(request) or Execution(Result(floor_plan={"rooms": []})))
    runtime = Runtime(tmp_path, adapter_factory=Adapter)
    try:
        document = {"project_units_per_meter": 10, "specification": {}, "candidate": {}}
        name = hint_maps.import_hint_map(runtime, document)
        run_id = flow.start(runtime, name, refinement_rounds=1, random_seed=19)
        record = wait(runtime, run_id)
        assert record["status"] == "completed", record["error"]
        case = record["cases"][0]
        assert case["status"] == "completed", case["error"]
        assert [s["name"] for s in case["stages"]] == ["Initial", "Refinement 1", "Post-process"]
        assert case["scoring"]["result"]["total_score"] == 90
        assert calls[0]["config"].solver.random_seed == 19
        assert export_stage(record, case, case["stages"][-1])["source"]["experiment"] == "ma1"
        hint_maps.delete_hint_map(runtime, name, document)
        retry_id = flow.retry(runtime, run_id)
        assert wait(runtime, retry_id)["snapshot"] == record["snapshot"]
        assert wait(runtime, retry_id)["cases"][0]["status"] == "completed"
    finally:
        runtime.close()
