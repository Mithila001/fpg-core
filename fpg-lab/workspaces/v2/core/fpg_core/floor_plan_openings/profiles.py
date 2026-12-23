from __future__ import annotations

from math import isfinite
from typing import TypeAlias

from pydantic import TypeAdapter

from ..generation_defaults import default_generation_document

from .config import FloorPlanOpeningsConfig

# Backward-compatible name. A profile is a named opening configuration preset.
OpeningGenerationProfile: TypeAlias = FloorPlanOpeningsConfig

def decode_opening_config(payload: dict) -> FloorPlanOpeningsConfig:
    config = TypeAdapter(FloorPlanOpeningsConfig).validate_python(payload)
    if not isfinite(config.solver.max_time_seconds):
        raise ValueError("Opening solver time limit must be finite")
    return config


DEFAULT_OPENING_CONFIG = decode_opening_config(
    default_generation_document()["generation_policy"]["opening_generation"]
)

# Backward-compatible preset name.
DEFAULT_OPENING_PROFILE = DEFAULT_OPENING_CONFIG
