"""Saved T03A evaluations and independently retrievable comparison cases."""

from fpg_lab.foundation.json_storage import read_json, write_json
from infrastructure.storage import run_root
from fpg_lab.foundation.run_storage import list_runs, new_run, now, observation_path, run_path, write_snapshot

ROOT = run_root("t_series", "t03a")


def save_evaluation(configuration, result):
    path = new_run(ROOT)
    document = {**result, "id": path.name}
    write_snapshot(path, configuration, document, {
        "run_id": path.name, "kind": "evaluation", "status": "completed", "created_at": now(),
    })
    return document


def load_evaluation(run_id):
    try:
        document = read_json(run_path(ROOT, run_id) / "results.zlib")
        return document if "specification_id" in document else None
    except (OSError, ValueError):
        return None


def begin_comparison(experiment):
    path = new_run(ROOT)
    evaluation = experiment["evaluation"]
    config = {key: experiment[key] for key in ("configuration", "settings", "system", "options")}
    config["evaluation_id"] = evaluation["id"]
    experiment.update(run_id=path.name, created_at=now())
    save_comparison(path, experiment, config)
    return path


def save_comparison(path, experiment, config=None):
    result = {k: v for k, v in experiment.items() if k not in ("configuration", "settings", "system")}
    result["evaluation"] = {"id": experiment["evaluation"]["id"]}
    write_snapshot(path, config, result, {
        "run_id": path.name, "kind": "comparison", "status": experiment["status"],
        "evaluation_id": result["evaluation"]["id"], "created_at": result["created_at"],
    })


def latest_comparison(evaluation_id):
    for path, info in list_runs(ROOT):
        if info.get("kind") == "comparison" and info.get("evaluation_id") == evaluation_id:
            try:
                return read_json(path / "results.zlib")
            except (OSError, ValueError):
                continue
    return None


def append_case(path, index, row):
    write_json(observation_path(path, index), row)
    outcome = row["outcome"]
    # History and charts need only the inputs consumed by aggregate().
    attempts = [
        {"status": attempt.get("status"), "details": {
            "first_feasible_seconds": (attempt.get("details") or {}).get("first_feasible_seconds"),
        }} for attempt in outcome.get("attempts", [])
    ]
    score = (outcome.get("evaluation") or {}).get("result") or {}
    return {**{key: row[key] for key in ("mode", "index", "seed", "duration")},
            "outcome": {"status": outcome["status"], "floor_plan": bool(outcome.get("floor_plan")),
                        "attempts": attempts, "evaluation": {"result": {
                            key: score.get(key) for key in ("total_score", "passed_critical")
                        }}}}


def read_case(run_id, index):
    return read_json(observation_path(run_path(ROOT, run_id), index))
