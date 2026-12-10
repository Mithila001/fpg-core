"""Optional discovery of isolated M-series flagship packages."""
from __future__ import annotations

from importlib import import_module
from pkgutil import iter_modules
from re import fullmatch


def register_flagships(runtime):
    entries = {}
    for module in sorted(iter_modules(__path__), key=lambda item: item.name):
        if module.ispkg and fullmatch(r"m[a-z]\d+", module.name):
            flagship = import_module(f"{__name__}.{module.name}")
            entries[module.name] = flagship.register_pages(runtime)
    return entries
