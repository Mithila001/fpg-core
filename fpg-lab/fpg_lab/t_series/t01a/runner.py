"""Bounded MAP-Elites and Optuna trial lifecycle."""

from __future__ import annotations

import os
import platform
from dataclasses import asdict, replace
from importlib.metadata import version
from time import monotonic

import numpy as np

from fpg_lab.core.results import error_payload
from fpg_lab.core.serialization import to_jsonable
from fpg_lab.inputs import FloorPlanRequest
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec

from . import storage
from .config import PRIVATE, PUBLIC, Settings
from .encoding import Encoding
from .evaluation import evaluate


def run(
    request, profile, settings: Settings, *, path=None, cancel=None, provenance=None, progress=None
):
    path = path or storage.create()
    try:
        with storage.claim():
            return _run(
                request,
                profile,
                settings,
                path=path,
                cancel=cancel,
                provenance=provenance,
                progress=progress,
            )
    except Exception as exc:
        try:
            data = storage.read(path)
        except (OSError, ValueError):
            data = {
                "version": 1,
                "run_id": path.name,
                "request": request,
                "profile": profile,
                "settings": asdict(settings),
                "provenance": provenance or {},
                "evaluated": 0,
                "usable": 0,
                "rejected": 0,
                "failed": 0,
                "skipped": 0,
                "elites": [],
                "history": [],
                "solver": [],
            }
        data.update(
            status="failed",
            stop_reason="execution_error",
            error=error_payload(exc, stage="startup"),
        )
        storage.snapshot(path, data)
        return data


def _run(
    request, profile, settings: Settings, *, path=None, cancel=None, provenance=None, progress=None
):
    from ribs.archives import GridArchive
    from ribs.emitters import GaussianEmitter
    from ribs.schedulers import Scheduler

    path = path or storage.create()
    started = monotonic()
    manifest = {
        "version": 1,
        "run_id": path.name,
        "status": "running",
        "process_id": os.getpid(),
        "request": request,
        "profile": profile,
        "settings": asdict(settings),
        "provenance": provenance or {},
        "versions": {
            "fpg_core": CoreConfigCodec().fpg_core_version,
            "ribs": version("ribs"),
            "numpy": np.__version__,
            "python": platform.python_version(),
            "fpg_lab": version("fpg-lab"),
        },
        "groups": {
            "public": sorted(room.value for room in PUBLIC),
            "private": sorted(room.value for room in PRIVATE),
        },
        "evaluated": 0,
        "usable": 0,
        "rejected": 0,
        "failed": 0,
        "skipped": 0,
        "interrupted": 0,
        "empty_retries": 0,
        "elites": [],
        "history": [],
        "stage_timings": {},
        "solver": [],
    }
    storage.snapshot(path, manifest)
    stage = "preparation"
    try:
        FloorPlanRequest.model_validate(request)
        validated = CoreConfigCodec().validate_payload(profile)
        manifest["profile_hash"] = validated.config_hash
        adapter = FpgCoreAdapter(validated.config)
        prepared = adapter.preprocess(request, debug=settings.diagnostics).result
        encoding = Encoding(prepared)
        dims = settings.dimensions(prepared)
        ranges = [(-1.0, 1.0), (-1.0, 1.0), (-0.5, dims[2] - 0.5)]
        types = {room.room_type for room in prepared.generation_spec.rooms}
        manifest.update(
            dimensions=dims,
            capacity=int(np.prod(dims)),
            relative_applicable=bool(types & PUBLIC) and bool(types & PRIVATE),
        )
        seed_seq = np.random.SeedSequence(settings.seed)
        init_seed, archive_seed, emitter_seed = seed_seq.spawn(3)
        rng = np.random.default_rng(init_seed)
        emitter_rng = np.random.default_rng(emitter_seed)
        archive = GridArchive(
            solution_dim=2 * len(encoding.slots) + 1,
            dims=dims,
            ranges=ranges,
            threshold_min=-1.0,
            learning_rate=1.0,
            qd_score_offset=0.0,
            seed=int(archive_seed.generate_state(1)[0]),
            extra_fields={"evaluation_id": ((), np.int64)},
        )
        bounds = [
            (1, len(encoding.grid.x_positions) - 2),
            (1, len(encoding.grid.y_positions) - 2),
        ] * len(encoding.slots)
        bounds += [(encoding.count_range.minimum, encoding.count_range.maximum)]
        sigma = [settings.coordinate_sigma if low != high else 0.0 for low, high in bounds[:-1]]
        sigma += [settings.hallway_sigma if bounds[-1][0] != bounds[-1][1] else 0.0]
        # pyribs requires strict bounds; fixed coordinates are held by zero sigma and decoding.
        emitter_bounds = [(low, high if high > low else high + 1e-9) for low, high in bounds]
        search = None
        if settings.engine == "optuna":
            config = replace(
                validated.config,
                candidate_search=replace(
                    validated.config.candidate_search, random_seed=settings.seed
                ),
            )
            search = FpgCoreAdapter(config).create_candidate_search(
                prepared, trial_count=settings.evaluations
            )
        manifest["preparation_seconds"] = monotonic() - started
        search_started = monotonic()
        records = {}
        scheduler = None
        previous_size = None
        while manifest["evaluated"] < settings.evaluations:
            if cancel is not None and cancel.is_set():
                manifest["stop_reason"] = "cancelled"
                break
            if monotonic() - search_started >= settings.seconds:
                manifest["stop_reason"] = "time_budget"
                break
            size = (
                min(settings.batch_size, settings.evaluations - manifest["evaluated"])
                if search is None
                else 1
            )
            if search is None:
                if scheduler is None or archive.empty or size != previous_size:
                    if scheduler is not None and archive.empty:
                        manifest["empty_retries"] += 1
                    emitter = GaussianEmitter(
                        archive,
                        sigma=sigma,
                        bounds=emitter_bounds,
                        batch_size=size,
                        initial_solutions=encoding.initialize(rng, size),
                        seed=int(emitter_rng.integers(0, 2**32, dtype=np.uint32)),
                    )
                    scheduler = Scheduler(archive, [emitter])
                    previous_size = size
                proposals = scheduler.ask()
            else:
                trial = search.ask()
                proposals = [None]
            before_data = archive.data(["index", "evaluation_id"], return_type="dict")
            before = dict(
                zip(
                    before_data["index"].tolist(),
                    before_data["evaluation_id"].tolist(),
                    strict=True,
                )
            )
            objectives = np.full(size, -1.0)
            measures = np.zeros((size, 3))
            ids = np.full(size, -1, dtype=np.int64)
            batch = []
            for i, vector in enumerate(proposals):
                if (
                    cancel is not None and cancel.is_set()
                ) or monotonic() - search_started >= settings.seconds:
                    manifest["skipped"] += size - i
                    break
                manifest["evaluated"] += 1
                number = manifest["evaluated"]
                try:
                    stage = "decoding"
                    raw, repairs = (
                        encoding.decode(vector) if search is None else (trial.candidate, 0)
                    )
                    stage = "evaluation"
                    record = evaluate(
                        adapter,
                        prepared,
                        raw,
                        number,
                        vector=vector.tolist() if vector is not None else None,
                        repairs=repairs,
                        debug=settings.diagnostics,
                        stop=lambda: (
                            "cancelled"
                            if cancel is not None and cancel.is_set()
                            else (
                                "time_budget"
                                if monotonic() - search_started >= settings.seconds
                                else None
                            )
                        ),
                    )
                    doc = to_jsonable(record)
                    if record.usable:
                        manifest["usable"] += 1
                        objectives[i] = record.score
                        measures[i] = [
                            record.measures.horizontal,
                            record.measures.vertical,
                            record.measures.hallway_count,
                        ]
                        ids[i] = number
                    elif record.error and record.error.get("rejected"):
                        manifest["rejected"] += 1
                    elif record.error and record.error.get("interrupted"):
                        manifest["interrupted"] += 1
                        manifest["stop_reason"] = record.error["message"]
                    else:
                        manifest["failed"] += 1
                        manifest["error"] = record.error
                    if search is not None:
                        if record.error and not record.error.get("rejected"):
                            search.fail_pending()
                        else:
                            search.record_score(
                                trial,
                                record.score if record.score is not None else 0.0,
                                usable=record.usable,
                            )
                    for key, duration in record.timings.items():
                        manifest["stage_timings"][key] = (
                            manifest["stage_timings"].get(key, 0) + duration
                        )
                    storage.snapshot(
                        path,
                        {
                            "record": doc,
                            "evaluated": number,
                            "usable": manifest["usable"],
                            "rejected": manifest["rejected"],
                            "stage": "evaluation",
                            "elapsed": monotonic() - search_started,
                        },
                        name="current",
                    )
                    batch.append(doc)
                    records[number] = doc
                    if record.error and not record.error.get("rejected"):
                        manifest["skipped"] += size - i - 1
                        break
                except Exception as exc:
                    if search is not None:
                        search.fail_pending()
                    manifest["failed"] += 1
                    manifest["error"] = error_payload(exc, stage=stage)
                    batch.append(
                        {"evaluation_id": number, "usable": False, "error": manifest["error"]}
                    )
                    manifest["skipped"] += size - i - 1
                    break
            if search is not None and not batch:
                search.fail_pending()
            stage = "archive"
            try:
                if search is None:
                    scheduler.tell(objectives, measures, evaluation_id=ids)
                elif objectives[0] >= 0:
                    # The baseline archive observes candidates and never influences Optuna.
                    archive.add(
                        np.zeros((1, archive.solution_dim)), objectives, measures, evaluation_id=ids
                    )
            except Exception:
                for doc in batch:
                    doc["archive_event"] = "uncommitted"
                    storage.append(path, doc)
                raise
            data = archive.data(
                ["index", "evaluation_id", "objective", "measures"], return_type="dict"
            )
            after = dict(zip(data["index"].tolist(), data["evaluation_id"].tolist(), strict=True))
            winners = {
                int(v): (int(k), "new" if int(k) not in before else "replaced")
                for k, v in after.items()
                if before.get(k) != v
            }
            manifest["last_archive_events"] = [
                {"evaluation_id": eid, "index": cell, "event": event}
                for eid, (cell, event) in winners.items()
            ]
            for doc in batch:
                item = winners.get(doc["evaluation_id"])
                doc["archive_event"] = item[1] if item else "none"
                doc["cell_index"] = item[0] if item else None
                storage.append(path, doc)
            elites = []
            for index, eid, score, vals in zip(
                data["index"],
                data["evaluation_id"],
                data["objective"],
                data["measures"],
                strict=True,
            ):
                item = records[int(eid)]
                elites.append(
                    {
                        "index": int(index),
                        "cell": archive.int_to_grid_index(np.array([index]))[0].tolist(),
                        "evaluation_id": int(eid),
                        "score": float(score),
                        "measures": vals.tolist(),
                        "record": item,
                    }
                )
            elites.sort(key=lambda item: (-item["score"], item["index"]))
            manifest["elites"] = elites
            manifest["selected_elite_ids"] = [
                e["evaluation_id"] for e in elites[: settings.elite_count]
            ]
            records = {e["evaluation_id"]: e["record"] for e in elites}
            manifest["elapsed"] = monotonic() - search_started
            manifest["occupied"] = len(elites)
            manifest["coverage"] = len(elites) / manifest["capacity"]
            manifest["throughput"] = (
                manifest["evaluated"] / manifest["elapsed"] if manifest["elapsed"] else 0
            )
            manifest["best_score"] = elites[0]["score"] if elites else None
            manifest["mean_score"] = (
                sum(e["score"] for e in elites) / len(elites) if elites else None
            )
            manifest["qd_score"] = sum(e["score"] for e in elites)
            history_entry = {
                k: manifest[k]
                for k in (
                    "evaluated",
                    "elapsed",
                    "occupied",
                    "coverage",
                    "best_score",
                    "mean_score",
                    "qd_score",
                )
            }
            storage.append(path, history_entry, name="history")
            manifest["history"].append(history_entry)
            if len(manifest["history"]) > 1000:
                # ponytail: coalesce old graph points; full batch history stays in JSONL.
                manifest["history"] = manifest["history"][::2]
            storage.snapshot(path, manifest)
            if progress:
                progress(manifest)
            if manifest.get("error"):
                manifest["stop_reason"] = "execution_error"
                break
            if manifest.get("stop_reason") in ("cancelled", "time_budget"):
                break
        else:
            manifest["stop_reason"] = "evaluation_budget"
        if "stop_reason" not in manifest:
            manifest["stop_reason"] = (
                "cancelled" if cancel is not None and cancel.is_set() else "time_budget"
            )
        manifest["status"] = (
            "failed"
            if manifest.get("error")
            else (
                "cancelled"
                if manifest["stop_reason"] == "cancelled"
                else ("completed" if manifest["elites"] else "no_usable_candidate")
            )
        )
    except Exception as exc:
        manifest["status"] = "failed"
        manifest["stop_reason"] = "execution_error"
        manifest["error"] = error_payload(exc, stage=stage)
    manifest["elapsed"] = monotonic() - locals().get("search_started", started)
    if manifest["status"] == "completed" and settings.solver_attempts:
        from .solver import solve

        solver_started = monotonic()
        manifest["status"] = "solving"
        storage.snapshot(path, manifest)
        for elite in manifest["elites"][: min(settings.elite_count, settings.solver_attempts)]:
            remaining = settings.solver_seconds - (monotonic() - solver_started)
            if remaining <= 0 or (cancel is not None and cancel.is_set()):
                break
            attempt = solve(manifest, elite, remaining)
            manifest["solver"].append(attempt)
            result = (attempt.get("result") or {}).get("result") or {}
            if (
                result.get("status") in ("feasible", "optimal")
                and manifest.get("time_to_first_feasible") is None
            ):
                manifest["time_to_first_feasible"] = (
                    manifest["elapsed"] + monotonic() - solver_started
                )
            storage.snapshot(path, manifest)
        manifest["solver_elapsed"] = monotonic() - solver_started
        manifest["status"] = "cancelled" if cancel is not None and cancel.is_set() else "completed"
    storage.snapshot(path, manifest)
    if progress:
        progress(manifest)
    return manifest
