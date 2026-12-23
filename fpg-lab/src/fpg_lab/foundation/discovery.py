"""Discover Lab experiment packages without initializing their UI."""

from importlib import import_module
from pkgutil import iter_modules
from re import fullmatch

SERIES = {
    "e_series": r"e\d{2,}[a-z]",
    "p_series": r"p\d{2,}[a-z]",
    "m_series": r"m[a-z]\d+",
    "t_series": r"t\d{2,}[a-z]",
    "l_series": r"l\d{2,}[a-z]",
}


def discover():
    for series, pattern in SERIES.items():
        package = import_module(f"fpg_lab.experiments.{series}")
        for info in sorted(iter_modules(package.__path__), key=lambda item: item.name):
            if info.ispkg and fullmatch(pattern, info.name):
                yield series, info.name, f"{package.__name__}.{info.name}"
