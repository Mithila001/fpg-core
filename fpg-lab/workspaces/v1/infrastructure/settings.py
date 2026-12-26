"""Locations of bundled documents and snapshot metadata."""

from pathlib import Path
import tomllib

DEFAULTS = Path(__file__).resolve().parent / "defaults"
with (DEFAULTS.parents[1] / "workspace.toml").open("rb") as stream:
    _manifest = tomllib.load(stream)

CORE_VERSION = _manifest["core"]["version"]
LEGACY_LAYOUT = _manifest.get("legacy_layout", False)
