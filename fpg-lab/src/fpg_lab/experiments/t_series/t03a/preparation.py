"""Prepare T03-A inputs using the trial's own configuration."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from random import SystemRandom

from fpg_core.domain import FloorPlanGenerationSpec

from fpg_lab.foundation.configuration import experiment_settings
from fpg_lab.foundation.serialization import to_jsonable
from fpg_lab.experiments.m_series.ma2.pipeline import SEED_LIMIT, execute_generation, validate_profile
from fpg_lab.experiments.m_series.ma2.preprocessing import coverage_settings, prepare_input

from .settings import read_settings, system_settings, validate_settings

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Prepared:
    specification: FloorPlanGenerationSpec
    size: str
    identity: str

    @property
    def floor(self):
        return self.specification.floor

    @property
    def rooms(self):
        return self.specification.rooms

    @property
    def room_relations(self):
        return self.specification.room_relations


def templates():
    return experiment_settings(ROOT, "templates.toml")


def specification_identity(spec, size, settings, document=None):
    value = {"specification": to_jsonable(spec), "size": size,
             "settings": settings, "system": system_settings() if document is None else document}
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()


def prepare(request, hallway_count, settings=None, *, document=None):
    settings = read_settings() if settings is None else settings
    validate_settings(settings)
    bounds = settings["hallway_count"]
    if type(hallway_count) is not int or not bounds["min"] <= hallway_count <= bounds["max"]:
        raise ValueError("Hallway count is outside the configured range")
    document = system_settings() if document is None else document
    profile = generation_profile(document)
    requirements, spec, _, _ = prepare_input(
        profile.config, request, hallway_count, coverage_settings(profile.payload), debug=False,
    )
    size = requirements["size"]
    return Prepared(spec, size, specification_identity(spec, size, settings, document))


def generation_profile(document):
    # T03-A already stores its explicit sizing in the Core preprocessing rows.
    # Pass the local generation policy without invoking MA2's sizing compiler.
    return validate_profile({**document, "ma2": document["ma1"]})


def generate_evaluated(saved, settings):
    document = system_settings()
    if saved["specification_id"] != specification_identity(saved["specification"], saved["size"], settings, document):
        raise ValueError("Configuration changed. Prepare and evaluate the arrangement again.")
    profile = generation_profile(document)
    seed = profile.config.floor_plan_solver.initial.solver.random_seed
    snapshot = {
        "configuration": profile.payload,
        "input": {"specification": saved["specification"]},
        "coverage": {"minimum_ratio": coverage_settings(profile.payload)["minimum_coverage_ratio"]},
        "initial_time_limit": None,
        "random_seed": SystemRandom().randrange(SEED_LIMIT) if seed is None else seed,
        "hallway_selection": {"mode": "fixed"},
        "maximum_attempts": 1,
        "refinement_rounds": 0,
    }
    return execute_generation(snapshot, collect_diagnostics=False, hint_points={
        point["room_id"]: [point["x"], point["y"]] for point in saved["points"]
    })
