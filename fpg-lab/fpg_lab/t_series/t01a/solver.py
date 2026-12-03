"""Portable exports and bounded initial solver attempts."""

from dataclasses import replace
from time import monotonic

from fpg_core.domain import CandidateMap, FloorPlanGenerationSpec
from pydantic import TypeAdapter

from fpg_lab.core.results import error_payload
from fpg_lab.core.serialization import to_jsonable
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec
from fpg_lab.integrations.fpg_core.hint_map import validate_export


def export(manifest, elite):
    record = elite["record"]
    result = {
        "version": 1,
        "request": manifest["request"],
        "candidate": record["refined"],
        "specification": record["specification"],
        "project_units_per_meter": manifest["profile"]["project_units_per_meter"],
        "source": {"run_id": manifest["run_id"], "evaluation_id": elite["evaluation_id"]},
    }
    validate_export(result)
    return result


def solve(manifest, elite, seconds):
    started = monotonic()
    try:
        document = export(manifest, elite)
        config = CoreConfigCodec().validate_payload(manifest["profile"]).config
        initial = config.floor_plan_solver.initial
        limited = replace(
            initial,
            solver=replace(
                initial.solver, max_time_seconds=min(seconds, initial.solver.max_time_seconds)
            ),
        )
        config = replace(
            config, floor_plan_solver=replace(config.floor_plan_solver, initial=limited)
        )
        candidate = TypeAdapter(CandidateMap).validate_python(document["candidate"])
        spec = TypeAdapter(FloorPlanGenerationSpec).validate_python(document["specification"])
        result = FpgCoreAdapter(config).solve_initial_floor_plan(spec, candidate, debug=False)
        return {
            "evaluation_id": elite["evaluation_id"],
            "duration": monotonic() - started,
            "result": to_jsonable(result),
            "error": None,
        }
    except Exception as exc:
        return {
            "evaluation_id": elite["evaluation_id"],
            "duration": monotonic() - started,
            "result": None,
            "error": error_payload(exc, stage="solver"),
        }
