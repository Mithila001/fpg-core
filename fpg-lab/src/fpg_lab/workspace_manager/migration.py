"""Copy legacy V1 records on demand and keep the originals available."""

from pathlib import Path
from shutil import copy2, copytree, rmtree
from uuid import uuid4

from fpg_lab.foundation.configuration import lab_settings, write_config
from fpg_lab.foundation.execution import claim_file
from fpg_lab.foundation.settings import DATA_DIR, LOCAL_CONFIG


def copy_missing(source, target):
    if target.exists() or not source.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with claim_file(target.parent / ".migration.lock", f"Migration in progress for {target}; retry"):
        if target.exists():
            return
        payload = target.parent / f".migration-{uuid4().hex}"
        try:
            if source.is_dir():
                copytree(source, payload, ignore=lambda _, names: {
                    name for name in names if name.endswith(".lock")
                })
            else:
                copy2(source, payload)
            if not target.exists():
                payload.rename(target)
        finally:
            if payload.is_dir():
                rmtree(payload)
            elif payload.exists():
                payload.unlink()


def legacy_configuration(workspace):
    if workspace.legacy_layout:
        target = LOCAL_CONFIG / workspace.id
        for experiment in workspace.experiments:
            copy_missing(LOCAL_CONFIG / experiment.id, target / experiment.id)
        for filename in ("trial-catalog.toml", "trial-catalog.json"):
            copy_missing(LOCAL_CONFIG / filename, target / filename)
        defaults = target / "experiment-defaults.toml"
        if not defaults.exists():
            with claim_file(target / ".migration.lock", f"Migration in progress for {target}; retry"):
                if not defaults.exists():
                    write_config(defaults, lab_settings().get("experiment_defaults", {}))


def legacy_runs(series, experiment, target):
    copy_missing(DATA_DIR / series / experiment / "runs", target)
