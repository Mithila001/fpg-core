"""Shared on-disk run layout. Experiment services own lifecycle and payloads."""

from datetime import datetime, timezone
from pathlib import Path
from re import fullmatch
from uuid import uuid4

from .json_storage import read_json, write_json
from .settings import workspace_data

FORMAT_VERSION = 1


def now():
    return datetime.now(timezone.utc).isoformat()


def run_root(series, experiment, *, workspace=None):
    return workspace_data(workspace) / series / experiment / "runs"


def run_path(root, run_id):
    name = str(run_id)
    if not fullmatch(r"[1-9][0-9]*|[a-f0-9]{32}", name):
        raise ValueError("Invalid run ID")
    return Path(root) / name


def new_run(root):
    path = run_path(root, uuid4().hex)
    path.mkdir(parents=True, exist_ok=False)
    return path


def metadata(path):
    return read_json(path / "metadata.json")


def write_metadata(path, summary):
    write_json(path / "metadata.json", {**summary, "format_version": FORMAT_VERSION})


def write_snapshot(path, configuration, results, summary):
    if configuration is not None:
        write_json(path / "configuration.json", configuration)
    write_json(path / "results.zlib", results)
    write_metadata(path, summary)


def list_runs(root):
    records = []
    for path in Path(root).glob("*/metadata.json"):
        try:
            records.append((path.parent, metadata(path.parent)))
        except (OSError, ValueError):
            continue
    return sorted(records, key=lambda item: item[1].get("created_at", ""), reverse=True)


def observation_path(path, index):
    if type(index) is not int or index < 0:
        raise ValueError("Invalid observation index")
    # ponytail: one file per observation. Use bounded chunks if inode count becomes limiting.
    return path / "observations" / str(index // 256) / f"{index}.zlib"
