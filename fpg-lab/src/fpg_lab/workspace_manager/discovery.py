"""Discover workspaces and experiments from TOML without importing their code."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from fpg_lab.foundation.settings import SOURCE_ROOT


@dataclass(frozen=True)
class Experiment:
    workspace: str
    id: str
    series: str
    module: str
    title: str
    description: str
    route: str | None


@dataclass(frozen=True)
class Workspace:
    id: str
    path: Path
    experiments: tuple[Experiment, ...]
    legacy_layout: bool
    core_check: str | None
    requires_core: bool


def _read(path):
    with path.open("rb") as stream:
        return tomllib.load(stream)


def discover(root=SOURCE_ROOT / "workspaces"):
    for manifest in sorted(root.glob("*/workspace.toml")):
        try:
            workspace = _read(manifest)
            path = manifest.parent
            code = workspace["id"]
            if code != path.name or not re.fullmatch(r"[a-z][a-z0-9_]*", code):
                raise ValueError("workspace id must match its directory")
            requires_core = workspace.get("requires_core", True)
            if type(requires_core) is not bool:
                raise ValueError("requires_core must be a boolean")
            experiments = []
            seen = set()
            for entry in sorted(path.glob("experiments/*/*/experiment.toml")):
                document = _read(entry)
                series, experiment = entry.parts[-3:-1]
                if (document["id"] != experiment
                        or not re.fullmatch(r"[a-z][a-z0-9_]*", experiment)
                        or not re.fullmatch(r"[a-z][a-z0-9_]*", series)
                        or experiment in seen):
                    raise ValueError(f"invalid or repeated experiment id at {entry}")
                seen.add(experiment)
                experiments.append(Experiment(
                    code, experiment, series, f"experiments.{series}.{experiment}",
                    document["title"], document["description"],
                    f"/experiments/{experiment}" if document["ui"] else None,
                ))
            yield Workspace(
                code, path, tuple(experiments), workspace.get("legacy_layout", False),
                workspace.get("core_check"), requires_core,
            )
        except (KeyError, OSError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid workspace manifest {manifest}: {exc}") from exc


def find_experiment(workspaces, reference):
    matches = [(workspace, experiment) for workspace in workspaces
               for experiment in workspace.experiments
               if reference in (experiment.id, f"{workspace.id}/{experiment.id}")]
    if len(matches) != 1:
        raise ValueError(f"Unknown or ambiguous experiment {reference!r}; use workspace/experiment")
    return matches[0]
