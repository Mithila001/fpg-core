"""Bootstrap one workspace in a fresh interpreter before importing its code."""

import importlib
import os
import runpy
import sys
from importlib.util import find_spec
from pathlib import Path

from fpg_lab.foundation.settings import SOURCE_ROOT, workspace_data

from .discovery import discover
from .migration import legacy_configuration


def activate(workspace):
    core_root = workspace.path / "core"
    expected = (core_root / "fpg_core" / "__init__.py").resolve()
    for package in ("fpg_core", "infrastructure", "experiments"):
        if any(name == package or name.startswith(f"{package}.") for name in sys.modules):
            raise RuntimeError(f"{package} is already loaded; start the workspace in a fresh process")
    sys.path[:0] = [str(workspace.path)]
    if workspace.requires_core:
        sys.path.insert(0, str(core_root))
        spec = find_spec("fpg_core")
        actual = Path(spec.origin).resolve() if spec and spec.origin else None
        if actual != expected or not expected.is_file() or not expected.is_relative_to(workspace.path):
            raise RuntimeError(f"Workspace {workspace.id} expected Core at {expected}, resolved {actual}")
        package = importlib.import_module("fpg_core")
        if Path(package.__file__).resolve() != expected:
            raise RuntimeError(f"Workspace {workspace.id} loaded the wrong Core: {package.__file__}")
    os.environ["FPG_LAB_WORKSPACE"] = workspace.id
    os.environ["NICEGUI_STORAGE_PATH"] = str(workspace_data() / ".nicegui")


def main():
    workspace_id, command, *args = sys.argv[1:]
    workspaces = {workspace.id: workspace for workspace in discover()}
    workspace = workspaces[workspace_id]
    activate(workspace)
    if command == "core-path":
        if not workspace.requires_core:
            raise SystemExit(f"Workspace {workspace.id} does not use FPG Core")
        print(sys.modules["fpg_core"].__file__)
        return
    if command == "verify":
        if workspace.requires_core:
            raise SystemExit(f"Workspace {workspace.id} requires Core verification")
        module = importlib.import_module("infrastructure.evaluation.verify")
        module.verify()
        return
    if command == "test":
        import pytest

        experiment_tests = workspace.path.relative_to(SOURCE_ROOT) / "experiments"
        raise SystemExit(pytest.main(["-o", f"testpaths={experiment_tests.as_posix()}", *args]))

    if command == "serve":
        from .server import serve

        if workspace.requires_core:
            legacy_configuration(workspace)
        serve(workspace, int(args[0]))
    else:
        if command == "run":
            if workspace.requires_core:
                legacy_configuration(workspace)
            command, *args = args
        sys.argv = [command, *args]
        runpy.run_module(command, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
