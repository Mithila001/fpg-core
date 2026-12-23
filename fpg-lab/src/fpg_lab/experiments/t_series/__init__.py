"""Optional discovery of self-contained T-series trial packages."""

from __future__ import annotations

from importlib import import_module
from pkgutil import iter_modules
from re import fullmatch


def register_trials() -> dict[str, tuple[str, str]]:
    entries: dict[str, tuple[str, str]] = {}
    for module in sorted(iter_modules(__path__), key=lambda item: item.name):
        if module.ispkg and fullmatch(r"t\d{2,}[a-z]", module.name):
            trial = import_module(f"{__name__}.{module.name}")
            register_pages = getattr(trial, "register_pages", None)
            if register_pages is not None:
                entries[module.name] = register_pages()
    return entries
