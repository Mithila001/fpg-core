"""Bind the shared M-series store to P-03-A configuration policies."""

from pathlib import Path

from fpg_lab.foundation.json_storage import read_json as read_json, write_json as write_json

from ..storage import FlagshipStore
from .configuration import default_profile, upgrade_profile
from .presets import upgrade_preset, validate_preset

ROOT = Path(__file__).resolve().parent


class Store(FlagshipStore):
    def __init__(self, root=None):
        super().__init__(ROOT, "P-03-A", upgrade_profile, upgrade_preset, validate_preset, root, default_profile)
