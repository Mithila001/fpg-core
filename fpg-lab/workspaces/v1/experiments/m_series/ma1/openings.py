"""Experiment-owned opening policy; use the public Core generator and shared domain."""
from math import isfinite

from fpg_core.floor_plan_openings import FloorPlanOpeningsConfig
from pydantic import TypeAdapter

OPENING_CONFIG = TypeAdapter(FloorPlanOpeningsConfig)


def decode_opening_config(payload):
    if not isinstance(payload, dict):
        raise ValueError("Opening generation configuration must be an object")
    config = OPENING_CONFIG.validate_python(payload)
    if not isfinite(config.solver.max_time_seconds):
        raise ValueError("Opening solver time limit must be finite")
    return config


OPENING_STAGE = "Openings"
