"""Interactive run persistence and background execution for P03A."""
from fpg_lab.foundation.activity import activity
from infrastructure.results import error_payload
from fpg_lab.foundation.serialization import to_jsonable
from .pipeline import SEED_LIMIT, SPEC, GenerationCancelled, active_specification, effective_profiles, prepare_generation, execute_generation

def prepare(runtime, request, configuration_id=None, **settings):
    profile_id = configuration_id or "research-default"
    return prepare_generation(request, runtime.store.profile(profile_id), configuration_id=profile_id, **settings)

@activity.work()
def start(runtime, *args, **kwargs):
    return _queue_snapshot(runtime, prepare(runtime, *args, **kwargs))


@activity.work()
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
    def progress(cases=None, status=None, error=None):
        changes = {}
        if cases is not None:
            changes["cases"] = to_jsonable(cases)
        if status:
            changes["status"] = status
        if error:
            changes["error"] = error
        try:
            runtime.store.update_run(run_id, check_stop=True, **changes)
        except InterruptedError as exc:
            raise GenerationCancelled() from exc

    snapshot = runtime.store.read_run(run_id)["snapshot"]
    result = execute_generation(snapshot, progress=progress, codec=runtime.codec, adapter_factory=runtime.adapter_factory)
    runtime.store.update_run(run_id, status=result["status"], cases=to_jsonable(result["cases"]), error=result["error"])
