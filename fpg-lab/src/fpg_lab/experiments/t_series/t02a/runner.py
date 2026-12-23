"""Bounded MAP-Elites search with permutation-aware mutation and replay."""
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import prod
from random import Random
from time import monotonic

from fpg_lab.foundation.serialization import to_jsonable
from fpg_lab.foundation.inputs import FloorPlanRequest
from fpg_lab.foundation.core_integration.adapter import FpgCoreAdapter
from fpg_lab.foundation.core_integration.config_codec import CoreConfigCodec

from . import storage
from .config import validate_config, with_seeding_defaults
from .geometry import Encoding, diversity_axes, measures
from .scoring import evaluate
from .seeding import initialize_seed


def new_manifest(path, request, config, settings, provenance=None):
    config = with_seeding_defaults(config)
    return {"version":storage.VERSION,"run_id":path.name,"created_at":datetime.now(timezone.utc).isoformat(),
            "save_results":not storage.is_temporary(path),
            "status":"running","stage":"preparing","stop_reason":None,"settings":asdict(settings),
            "request":request,"configuration":config,"provenance":provenance or {},
            "configuration_hash":sha256(json.dumps(config,sort_keys=True,allow_nan=False).encode()).hexdigest(),
            "evaluated":0,"passed":0,"provisional":0,"elapsed":0.,"capacity":0,
            "coverage":0.,"passing_cells":0,"best_score":None,"elites":[],"observation_ids":[],"passing_candidates":[],
            "history":[],"stage_timings":{},"lifecycle":{"random":0,"guided_random":0,"mutation":0,"new":0,
                "replaced":0,"not_improved":0},"error":None}


def run(request, config, settings, *, path, cancel=None, provenance=None, manifest=None):
    config = with_seeding_defaults(config)
    data = manifest if manifest is not None else new_manifest(path,request,config,settings,provenance)
    storage.snapshot(path,data)
    begun = monotonic()
    search_started = None
    elites = {}
    try:
        import numpy as np
        from ribs.archives import GridArchive

        validate_config(config)
        request = FloorPlanRequest.model_validate(request).model_dump(mode="json")
        core = CoreConfigCodec().validate_for_flow(config["preprocessing_profile"],"t02a")
        data["effective_core"] = core.payload
        prepared = FpgCoreAdapter(core.config).preprocess(request,debug=False).result
        encoding = Encoding(prepared)
        search = config["search"]
        axes = diversity_axes(encoding,search["descriptor_bins"])
        dims = [a["bins"] for a in axes]
        capacity = prod(dims)
        if capacity > 10000:
            raise ValueError("Archive exceeds 10,000 cells; reduce descriptor_bins")
        archive = GridArchive(solution_dim=encoding.solution_dim,dims=dims,
                              ranges=[a["range"] for a in axes],seed=settings.seed,
                              extra_fields={"evaluation_id":((),np.int64)})
        rng = Random(settings.seed)
        data.update(axes=axes,dimensions=dims,capacity=capacity,
                    floor={"width":encoding.width,"length":encoding.length},
                    grid={"x_positions":list(encoding.grid.x_positions),
                          "y_positions":list(encoding.grid.y_positions)},
                    room_slots=[{"room_id":str(r.id),"room_type":r.room_type.value,
                                 "size":to_jsonable(r.size)} for r in encoding.slots],
                    room_relations=to_jsonable(prepared.generation_spec.room_relations),
                    core_version=core.fpg_core_version,preparation_seconds=monotonic()-begun,
                    stage="search")
        storage.snapshot(path,data)
        search_started = monotonic()
        for number in range(1,settings.evaluations+1):
            if cancel is not None and cancel.is_set():
                data["stop_reason"] = "cancelled"
                break
            if monotonic()-search_started >= settings.seconds:
                data["stop_reason"] = "time_budget"
                break
            started = monotonic()
            parent_id = None
            operation = "random"
            if archive.empty or number<=search["initial_seeds"] or rng.random()<search["random_fraction"]:
                genome, operation = initialize_seed(encoding, rng, config["seeding"])
                data["lifecycle"]["random"] += 1
                if operation == "guided_random":
                    data["lifecycle"]["guided_random"] += 1
            else:
                parent = archive.sample_elites(1)
                parent_id = int(parent["evaluation_id"][0])
                genome,operation = encoding.mutate(encoding.unpack(parent["solution"][0]),rng,search)
                data["lifecycle"]["mutation"] += 1
            decoded = encoding.decode(genome)
            decode_time = monotonic()-started
            tick = monotonic()
            score = evaluate(decoded,prepared.generation_spec,config)
            raw,archive_values = measures(decoded,encoding.width,encoding.length,axes)
            score_time = monotonic()-tick
            tick = monotonic()
            hints,snapping = encoding.snap(decoded,prepared)
            snap_time = monotonic()-tick
            tick = monotonic()
            index = int(archive.index_of_single(archive_values))
            add = archive.add_single(genome.vector(),score["score"],archive_values,evaluation_id=number)
            outcome = {0:"not_improved",1:"replaced",2:"new"}[int(add["status"])]
            archive_time = monotonic()-tick
            times = {"decode":decode_time,"evaluation":score_time,"snap":snap_time,"archive":archive_time}
            if score.get("timings"):
                times.update(score["timings"])
            for key,value in times.items():
                data["stage_timings"][key] = data["stage_timings"].get(key,0.)+value
            record = {"evaluation_id":number,"parent_id":parent_id,"mutation":operation,
                      "genome":genome.vector(),"first":[str(encoding.slots[i].id) for i in genome.first
                                                       if i<len(encoding.rooms)+genome.hallway_count],
                      "second":[str(encoding.slots[i].id) for i in genome.second
                                                        if i<len(encoding.rooms)+genome.hallway_count],
                      "rectangles":[asdict(r) for r in decoded],"scores":score,
                      "measures":raw,"archive_measures":archive_values,"cell":index,"outcome":outcome,
                      "hint_map":to_jsonable(hints),"snapping":snapping,"timings":times}
            data["observation_ids"].append(storage.append(path, record))
            data["evaluated"] = number
            data["passed" if score["passed"] else "provisional"] += 1
            if score["passed"]:
                data["passing_candidates"].append({"evaluation_id":number,"score":score["score"],
                    "passed":True,"cell":index})
            data["lifecycle"][outcome] += 1
            if outcome != "not_improved":
                elites[index] = {"evaluation_id":number,"cell":index,"score":score["score"],
                                 "passed":score["passed"],"measures":raw,
                                 "archive_measures":archive_values}
            if number % settings.batch_size == 0 or number == settings.evaluations:
                _progress(data,elites,search_started)
                storage.snapshot(path,data)
        if data["stop_reason"] is None:
            data["stop_reason"] = "evaluation_budget"
        data["status"] = "cancelled" if data["stop_reason"]=="cancelled" else "completed"
        data["stage"] = "finished"
    except Exception as exc:
        data.update(status="failed",error=f"{type(exc).__name__}: {exc}",stop_reason="error")
    finally:
        if search_started is not None:
            _progress(data,elites,search_started)
        storage.snapshot(path,data)
    return data


def _progress(data, elites, started):
    values = list(elites.values())
    scores = [r["score"] for r in values]
    data.update(elapsed=monotonic()-started,elites=sorted(values,key=lambda r:-r["score"]),
                best_score=max(scores) if scores else None,
                coverage=len(values)/data["capacity"] if data["capacity"] else 0.,
                passing_cells=sum(r["passed"] for r in values),
                qd_score=sum(scores))
    row = {k:data[k] for k in ("evaluated","passed","provisional","elapsed",
                               "best_score","coverage","passing_cells","qd_score")}
    row["occupied"] = len(values)
    if data["history"] and data["history"][-1]["evaluated"] == data["evaluated"]:
        data["history"][-1] = row
    else:
        data["history"].append(row)
