"""Locations of bundled documents and snapshot metadata."""

from pathlib import Path
import tomllib

DEFAULTS = Path(__file__).resolve().parent / "defaults"
with (DEFAULTS.parents[1] / "workspace.toml").open("rb") as stream:
    CORE_VERSION = tomllib.load(stream)["core"]["version"]
