"""Bounded MAP-Elites trial lifecycle with observed mutation lineage."""

from __future__ import annotations

import os
import platform
from dataclasses import asdict
from importlib.metadata import version
from time import monotonic

import numpy as np

from fpg_lab.foundation.results import error_payload
from fpg_lab.foundation.serialization import to_jsonable
from fpg_lab.foundation.inputs import FloorPlanRequest
from fpg_lab.foundation.core_integration.config_codec import CoreConfigCodec

from . import storage
from .config import MANIFEST_VERSION, PRIVATE, PUBLIC, Settings
from .encoding import Encoding
from .evaluation import evaluate
from .scoring import TrialAdapter
from .trial_profile import profile_hash, split_profile


def _lifecycle():
    return dict(random_generated=0, mutation_generated=0, random_evaluated=0,
                mutation_evaluated=0, new=0, replaced=0, no_improvement=0,
                uncommitted=0)


def _record_batch(manifest, path, batch, winners, *, committed=True):
    """Record actual batch winners (not provisional per-candidate insert statuses)."""
    lineage = []
    for doc in batch:
        item = winners.get(doc["evaluation_id"])
        event = item[1] if item else "none" if committed else "uncommitted"
        doc["archive_event"] = event
        doc["cell_index"] = item[0] if item else None
        if doc.get("usable"):
            outcome = event if event != "none" else "no_improvement"
            manifest["lifecycle"][outcome] += 1
        else:
            error = doc.get("error") or {}
            outcome = "rejected" if error.get("rejected") else (
                "interrupted" if error.get("interrupted") else "failed"
            )
        doc["outcome"] = outcome
        storage.append(path, doc)
        lineage.append({key: doc.get(key) for key in (
            "evaluation_id", "batch_id", "source", "parent_evaluation_id",
            "parent_score", "parent_score_type", "score", "outcome",
        )})
    manifest["last_batch"] = lineage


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
                "version": MANIFEST_VERSION,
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
                "lifecycle": _lifecycle(),
                "batch_count": 0,
                "last_batch": [],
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

    class ObservedArchive(GridArchive):
        # GaussianEmitter.ask samples its parents through this public method in
        # pyribs 0.12.0. Observe the actual sample, never draw extra random values.
        def sample_elites(self, n, replace=True):
            sample = super().sample_elites(n, replace=replace)
            self.parent_samples.extend(
                (int(eid), float(score)) for eid, score in
                zip(sample["evaluation_id"], sample["objective"], strict=True)
            )
            return sample

    path = path or storage.create()
    started = monotonic()
    manifest = {
        "version": MANIFEST_VERSION,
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
        "critical_rejected": 0,
        "best_rejected_critical_score": None,
        "best_rejected_evaluation_id": None,
        "failed": 0,
        "skipped": 0,
        "interrupted": 0,
        "empty_retries": 0,
        "elites": [],
        "history": [],
        "stage_timings": {},
        "lifecycle": _lifecycle(),
        "batch_count": 0,
        "last_batch": [],
    }
    storage.snapshot(path, manifest)
    stage = "preparation"
    try:
        FloorPlanRequest.model_validate(request)
        core_profile, extras = split_profile(profile)
        validated = CoreConfigCodec().validate_for_flow(core_profile, "t01a")
        manifest["profile_hash"] = profile_hash(profile)
        manifest["effective_core"] = validated.payload
        adapter = TrialAdapter(validated.config, extras)
        prepared = adapter.preprocess(request, debug=settings.diagnostics).result
        encoding = Encoding(prepared)
        axes = settings.axes(prepared)
        dims = tuple(axis["bins"] for axis in axes)
        ranges = [axis["range"] for axis in axes]
        types = {room.room_type for room in prepared.generation_spec.rooms}
        manifest.update(
            dimensions=dims,
            axes=axes,
            capacity=int(np.prod(dims)),
            relative_applicable=bool(types & PUBLIC) and bool(types & PRIVATE),
        )
        seed_seq = np.random.SeedSequence(settings.seed)
        init_seed, archive_seed, emitter_seed = seed_seq.spawn(3)
        rng = np.random.default_rng(init_seed)
        emitter_rng = np.random.default_rng(emitter_seed)
        archive = ObservedArchive(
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
        manifest["preparation_seconds"] = monotonic() - started
        storage.snapshot(path, manifest)
        search_started = monotonic()
        records = {}
        scheduler = None
        previous_size = None
        near_miss = None
        while manifest["evaluated"] < settings.evaluations:
            if cancel is not None and cancel.is_set():
                manifest["stop_reason"] = "cancelled"
                break
            if monotonic() - search_started >= settings.seconds:
                manifest["stop_reason"] = "time_budget"
                break
            size = min(settings.batch_size, settings.evaluations - manifest["evaluated"])
            fallback_parents = None
            if scheduler is None or archive.empty or size != previous_size:
                if scheduler is not None and archive.empty:
                    manifest["empty_retries"] += 1
                initial = encoding.initialize(rng, size)
                # When strict checks leave the archive empty, alternate fresh
                # exploration with mutations of the closest rejected candidate.
                if archive.empty and near_miss and manifest["empty_retries"] % 2 == 1:
                    vector = np.asarray(near_miss["vector"])
                    initial = np.clip(
                        vector + emitter_rng.normal(0, sigma, size=(size, len(vector))),
                        [low for low, _ in bounds], [high for _, high in bounds],
                    )
                    fallback_parents = [(near_miss["evaluation_id"], near_miss["critical_score"])] * size
                emitter = GaussianEmitter(
                    archive,
                    sigma=sigma,
                    bounds=emitter_bounds,
                    batch_size=size,
                    initial_solutions=initial,
                    seed=int(emitter_rng.integers(0, 2**32, dtype=np.uint32)),
                )
                scheduler = Scheduler(archive, [emitter])
                previous_size = size
            source = "random" if archive.empty and not fallback_parents else "mutation"
            archive.parent_samples = []
            proposals = scheduler.ask()
            parents = fallback_parents or archive.parent_samples
            if source == "mutation" and len(parents) != len(proposals):
                raise RuntimeError("Mutation parent tracking does not match emitted candidates")
            manifest["batch_count"] += 1
            manifest["lifecycle"][f"{source}_generated"] += len(proposals)
            before_data = archive.data(["index", "evaluation_id"], return_type="dict")
            before = dict(
                zip(
                    before_data["index"].tolist(),
                    before_data["evaluation_id"].tolist(),
                    strict=True,
                )
            )
            objectives = np.full(size, -1.0)
            measures = np.zeros((size, len(dims)))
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
                manifest["lifecycle"][f"{source}_evaluated"] += 1
                parent_id, parent_score = parents[i] if source == "mutation" else (None, None)
                origin = {
                    "batch_id": manifest["batch_count"],
                    "source": source,
                    "parent_evaluation_id": parent_id,
                    "parent_score": parent_score,
                    "parent_score_type": ("critical" if fallback_parents else "functional")
                    if parent_id is not None else None,
                }
                try:
                    stage = "decoding"
                    raw, repairs = encoding.decode(vector)
                    stage = "evaluation"
                    record = evaluate(
                        adapter,
                        prepared,
                        raw,
                        number,
                        vector=vector.tolist(),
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
                    doc.update(origin)
                    if record.usable:
                        manifest["usable"] += 1
                        objectives[i] = record.score
                        measures[i] = record.measures.archive_values()
                        ids[i] = number
                    elif record.error and record.error.get("rejected"):
                        manifest["rejected"] += 1
                        critical = getattr(record.scoring, "critical_score", None)
                        if critical is not None and record.score is not None:
                            manifest["critical_rejected"] += 1
                            rank = (critical, record.score)
                            if near_miss is None or rank > near_miss["rank"]:
                                near_miss = {"rank": rank, "evaluation_id": number,
                                             "vector": record.vector, "critical_score": critical}
                                manifest["best_rejected_critical_score"] = critical
                                manifest["best_rejected_evaluation_id"] = number
                    elif record.error and record.error.get("interrupted"):
                        manifest["interrupted"] += 1
                        manifest["stop_reason"] = record.error["message"]
                    else:
                        manifest["failed"] += 1
                        manifest["error"] = record.error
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
                            "critical_rejected": manifest["critical_rejected"],
                            "best_rejected_critical_score": manifest["best_rejected_critical_score"],
                            "best_rejected_evaluation_id": manifest["best_rejected_evaluation_id"],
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
                    manifest["failed"] += 1
                    manifest["error"] = error_payload(exc, stage=stage)
                    batch.append(
                        {"evaluation_id": number, "usable": False, "error": manifest["error"], **origin}
                    )
                    manifest["skipped"] += size - i - 1
                    break
            stage = "archive"
            try:
                # No accepted candidates means no insertion can occur. The
                # empty-archive path recreates the scheduler on the next batch,
                # so do not submit a batch of rejection sentinels to pyribs.
                if not archive.empty or np.any(ids >= 0):
                    scheduler.tell(objectives, measures, evaluation_id=ids)
            except Exception:
                _record_batch(manifest, path, batch, {}, committed=False)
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
            _record_batch(manifest, path, batch, winners)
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
            storage.append(path, history_entry, name="history", index=manifest["batch_count"])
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
    storage.snapshot(path, manifest)
    if progress:
        progress(manifest)
    return manifest
