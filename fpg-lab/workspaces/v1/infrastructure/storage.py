"""Preserve access to V1 runs created before workspace namespacing."""

from fpg_lab.foundation.run_storage import run_root as workspace_run_root
from fpg_lab.workspace_manager.migration import legacy_runs

from .settings import LEGACY_LAYOUT


def run_root(series, experiment):
    path = workspace_run_root(series, experiment)
    if LEGACY_LAYOUT:
        legacy_runs(series, experiment, path)
    return path
