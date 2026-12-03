"""Optional discovery of self-contained T-series trial packages."""

from __future__ import annotations

from importlib import import_module
from pkgutil import iter_modules
from re import fullmatch
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fpg_lab.runtime import LabRuntime


def register_trials(runtime: LabRuntime) -> dict[str, tuple[str, str]]:
    entries: dict[str, tuple[str, str]] = {}
    for module in sorted(iter_modules(__path__), key=lambda item: item.name):
        if module.ispkg and fullmatch(r"t\d{2,}[a-z]", module.name):
            trial = import_module(f"{__name__}.{module.name}")
            entries[module.name] = trial.register_pages(runtime)
    return entries
