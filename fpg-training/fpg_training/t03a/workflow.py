
"""Persistent study, checkpoint selection, and compact experiment reports."""

from copy import deepcopy
import csv
from hashlib import sha256
from pathlib import Path
from statistics import fmean, pstdev
from time import monotonic

from .training import freeze, read_json, train, write_json


def deadline(seconds):
    return monotonic() + seconds if seconds is not None else None


def optimize(path, settings, scenarios, config, *, development=False):
    import optuna

    plan = config["study"]
    recovery = path / "interrupted-trial.json"
    storage = f"sqlite:///{(path / 'study.sqlite3').resolve().as_posix()}"
    frozen = {k: config[k] for k in ("environment", "ppo", "training", "validation")}
    frozen["rollout_choices"] = plan["rollout_choices"]
    freeze(path / "study-protocol.json", frozen)
    threshold = (config["training"]["steps"] + 3) // 4
    study = optuna.create_study(study_name="t03a", direction="maximize", storage=storage,
                                load_if_exists=True,
                                sampler=optuna.samplers.TPESampler(seed=config["training"]["seed"]),
                                pruner=optuna.pruners.MedianPruner(
                                    n_startup_trials=5, n_warmup_steps=threshold))
    stop = deadline(plan.get("seconds"))
    interval, budget = (config["training"][k] for k in ("validation_every", "steps"))
    for n_steps in plan["rollout_choices"]:
        size = n_steps * config["ppo"]["n_envs"]
        if not size or budget % size or interval % size or size % config["ppo"]["batch_size"]:
            raise ValueError("Study rollout choices must divide the training and validation budgets")

    def objective(trial):
        candidate = deepcopy(config)
        candidate["ppo"].update(
            learning_rate=trial.suggest_float("learning_rate", .00001, .001, log=True),
            gamma=trial.suggest_float("gamma", .98, .999),
            ent_coef=trial.suggest_float("ent_coef", .0001, .05, log=True),
            n_steps=trial.suggest_categorical("n_steps", plan["rollout_choices"]))
        candidate["environment"].update(
            movement=trial.suggest_float("movement", .05, .20),
            steps_per_object=trial.suggest_categorical("steps_per_object", [5, 10, 15]),
            zone_probability=trial.suggest_float("zone_probability", .5, 1),
            quality_coefficient=trial.suggest_float("quality_coefficient", .5, 2))
        artifact = trial.user_attrs.get("artifact", f"trial-{trial.number:04}")
        trial.set_user_attr("artifact", artifact)
        trial_path = path / artifact
        progress_file = trial_path / "progress.json"
        prior = read_json(progress_file)["validations"] if progress_file.exists() else []
        best_score = max((row["score"] for row in prior), default=-1.0)
        running_best = -1.0
        for row in prior:
            running_best = max(running_best, row["score"])
            trial.report(running_best, row["step"])

        def prune(step, metrics):
            nonlocal best_score
            best_score = max(best_score, metrics["score"])
            trial.report(best_score, step)
            if step < budget and trial.should_prune():
                raise optuna.TrialPruned()

        # Save the active trial before training. A later process may restart
        # this trial from its latest completed PPO update.
        write_json(recovery, {"trial": trial.number, "artifact": artifact, "params": trial.params})
        try:
            metrics = train(trial_path, settings, scenarios, candidate, deadline=stop, on_validation=prune)
            progress = read_json(trial_path / "progress.json")
            training_seconds = sum(s["seconds"] for s in progress["segments"])
            trial.set_user_attr("validation", {k: v for k, v in metrics.items() if k != "episodes"})
            trial.set_user_attr("training_seconds", training_seconds)
            trial.set_user_attr("steps_per_second", budget / training_seconds if training_seconds else None)
        except (KeyboardInterrupt, TimeoutError):
            raise
        except optuna.TrialPruned:
            progress = read_json(progress_file)
            progress["status"] = "pruned"
            write_json(progress_file, progress)
            recovery.unlink(missing_ok=True)
            raise
        except Exception:
            recovery.unlink(missing_ok=True)
            raise
        recovery.unlink(missing_ok=True)
        return metrics["score"]

    trials = study.get_trials(deepcopy=False)
    finished = {"COMPLETE", "PRUNED", "FAIL"}
    if recovery.exists():
        pending = read_json(recovery)
        old = trials[pending["trial"]]
        if old.state.name == "RUNNING":
            study.tell(old.number, state=optuna.trial.TrialState.FAIL)
        if old.state.name not in ("COMPLETE", "PRUNED") and not any(
            t.state.name == "WAITING" and t.user_attrs.get("artifact") == pending["artifact"] for t in trials
        ):
            study.enqueue_trial(pending["params"], user_attrs={"artifact": pending["artifact"]})
        trials = study.get_trials(deepcopy=False)
    # Count unique attempted configurations, so retries consume the original slot.
    attempted = {t.user_attrs.get("artifact", str(t.number))
                 for t in trials if t.state.name in finished}
    waiting = sum(t.state.name == "WAITING" for t in study.get_trials(deepcopy=False))
    remaining = max(waiting, plan["target_trials"] - len(attempted) + waiting)
    try:
        if remaining and (stop is None or monotonic() < stop):
            study.optimize(objective, n_trials=remaining, n_jobs=1,
                           timeout=max(0, stop - monotonic()) if stop is not None else None,
                           catch=(RuntimeError, ValueError))
    finally:
        export_trials(path, study)
    attempted = {t.user_attrs.get("artifact", str(t.number)) for t in study.get_trials()
                 if t.state.name in finished}
    if len(attempted) < plan["target_trials"] or recovery.exists():
        raise TimeoutError("Study stopped before reaching its cumulative trial target. Resume the same output directory.")
    chosen = select(path, study, settings, scenarios, config)
    if plan["final_evaluation"]:
        from .solver_evaluation import evaluate_checkpoint
        checkpoint = path / chosen["checkpoint"]
        selected_config = deepcopy(config)
        selected_config["environment"] = chosen["environment"]
        digest = sha256(checkpoint.read_bytes()).hexdigest()[:16]
        split = "development" if development else "test"
        evaluate_checkpoint(path / f"evaluation-{split}-{digest}", checkpoint, settings, scenarios,
                            selected_config, split=split, deadline=deadline(config["solver"].get("budget_seconds")))


def export_trials(path, study):
    from optuna.trial import TrialState

    ordered = sorted(study.get_trials(states=(TrialState.COMPLETE,)), key=lambda t: (-t.value, t.number))
    ranks = {t.number: i + 1 for i, t in enumerate(ordered)}
    write_json(path / "trials.json", [
        {"number": t.number, "state": t.state.name, "rank": ranks.get(t.number),
         "score": t.value, "params": t.params, "metrics": t.user_attrs,
         "intermediate": {str(k): v for k, v in t.intermediate_values.items()}}
        for t in study.get_trials()
    ])


def select(path, study, settings, scenarios, config):
    from optuna.trial import TrialState

    ordered = sorted(study.get_trials(states=(TrialState.COMPLETE,)), key=lambda t: (-t.value, t.number))
    if not ordered:
        raise RuntimeError("No completed trial is available for selection")
    candidates = []
    options = config["confirmation"]
    seeds = list(dict.fromkeys([config["training"]["seed"], *options["seeds"]]))
    stop = deadline(options.get("seconds"))
    for trial in ordered[:3]:
        folder = path / trial.user_attrs["artifact"]
        spec = read_json(folder / "training.json")
        item = {"trial": trial.number, "checkpoint": (folder / "best.zip").relative_to(path).as_posix(),
                "environment": spec["environment"], "score": trial.value,
                "validation": trial.user_attrs["validation"], "confirmation": []}
        if options["enabled"]:
            candidate = deepcopy(config)
            candidate.update(environment=spec["environment"], ppo=spec["ppo"])
            for seed in seeds:
                target = folder / f"confirmation-{options['steps']}" / f"seed-{seed}"
                metrics = train(target, settings, scenarios, candidate, steps=options["steps"],
                                seed=seed, deadline=stop)
                item["confirmation"].append({"seed": seed, **{k: v for k, v in metrics.items() if k != "episodes"}})
            item["score"] = fmean(row["score"] for row in item["confirmation"])
            item["score_std"] = pstdev(row["score"] for row in item["confirmation"])
            item["confirmation_means"] = {k: fmean(r[k] for r in item["confirmation"])
                                          for k in ("critical_score", "functional_score", "improvement", "seconds")}
        candidates.append(item)
    candidates.sort(key=lambda item: (-item["score"], item["trial"]))
    chosen = {**candidates[0], "shortlist": candidates}
    write_json(path / "selection.json", chosen)
    return chosen


def report(path, status):
    def optional(name):
        p = path / name
        return read_json(p) if p.exists() else None

    training = []
    for file in sorted(path.rglob("progress.json")):
        result = read_json(file)
        segments = result["segments"]
        elapsed = sum(segment["seconds"] for segment in segments)
        steps = sum(segment["steps"] for segment in segments)
        training.append({"directory": file.parent.relative_to(path).as_posix(), "status": result["status"],
                         "steps": steps, "seconds": elapsed, "steps_per_second": steps / elapsed if elapsed else None,
                         "validation_checks": len(result["validations"]), "best_step": result.get("best_step"),
                         "best_score": max((v["score"] for v in result["validations"]), default=None)})
    evaluation = {}
    csv_rows = []
    for file in sorted(path.rglob("summary.json")):
        if not (file.parent / "evaluation.json").exists():
            continue
        result = read_json(file)
        name = file.parent.relative_to(path).as_posix()
        evaluation[name] = {k: v for k, v in result.items() if k != "rows"}
        csv_rows.extend({"evaluation": name, **r} for r in result["rows"])
    if csv_rows:
        write_csv(path / "solver-results.csv", csv_rows)
    trials = optional("trials.json") or []
    if trials:
        write_csv(path / "trials.csv", [{**r, "params": str(r["params"]), "metrics": str(r["metrics"]),
                                         "intermediate": str(r["intermediate"])} for r in trials])
    context = optional("run.json")
    result = {"status": status, "run": context, "source_versions": optional("sources.json"),
              "split_counts": optional("split-counts.json"), "benchmark": optional("benchmark.json"),
              "training": training, "trials": trials, "selection": optional("selection.json"),
              "evaluation": evaluation,
              "artifact_bytes": sum(file.stat().st_size for file in path.rglob("*")
                                    if file.is_file() and file.name not in ("report.json", "report.md"))}
    write_json(path / "report.json", result)
    lines = ["# T03-A PPO experiment", "", f"Status: {status}",
             f"Dataset: {result['split_counts']}", f"Artifact bytes: {result['artifact_bytes']}"]
    if result["benchmark"]:
        lines.append(f"Benchmark: {result['benchmark']}")
    if training:
        lines.extend(["", "Run | Steps | Seconds | Best validation", "--- | ---: | ---: | ---:"])
        lines.extend(f"{r['directory']} | {r['steps']} | {r['seconds']:.1f} | {r['best_score']}" for r in training)
    for state in ("COMPLETE", "PRUNED", "FAIL", "RUNNING", "WAITING"):
        count = sum(r["state"] == state for r in trials)
        if count:
            lines.append(f"\n{state} trials: {count}")
    if result["selection"]:
        lines.append(f"\nSelected checkpoint: `{result['selection']['checkpoint']}`")
    for name, data in evaluation.items():
        lines.extend(["", f"{name} ({data['completed']}/{data['planned']})",
                      "", "Strategy | Feasibility | Critical pass | Valid quality | Errors",
                      "--- | ---: | ---: | ---: | ---:"])
        lines.extend(f"{key} | {row['feasibility_rate']} | {row['critical_pass_rate']} | "
                     f"{row['valid_quality']} | {row['errors']}" for key, row in data["comparisons"].items())
    lines.append("\nSee report.json for machine-readable results and the run directory for frozen inputs and validation records.")
    (path / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
