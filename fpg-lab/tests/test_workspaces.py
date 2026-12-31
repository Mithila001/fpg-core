"""Focused checks for workspace isolation and the migrated MA2 baseline."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from urllib.request import urlopen

from fpg_lab.foundation.activity import Activity
from fpg_lab.foundation.run_storage import write_snapshot
from fpg_lab.foundation.settings import SOURCE_ROOT
from fpg_lab.workspace_manager.discovery import discover
from fpg_lab.workspace_manager.lifecycle import WorkspaceManager


def test_catalogue_reads_manifests_without_loading_implementations():
    catalogue = {workspace.id: {experiment.id for experiment in workspace.experiments}
                 for workspace in discover()}
    assert {"ma1", "ma2", "t01a", "t02a", "t03a"} <= catalogue["v1"]
    assert "p03a" in catalogue["v2"]
    assert not {"fpg_core", "infrastructure", "experiments"} & sys.modules.keys()
    assert not next(item for item in discover() if item.id == "v3").requires_core


def test_workspace_requires_core_manifest_flag_is_a_boolean(tmp_path):
    workspace = tmp_path / "sample"
    workspace.mkdir()
    (workspace / "workspace.toml").write_text('id = "sample"\nrequires_core = "false"\n', encoding="utf-8")
    try:
        list(discover(tmp_path))
    except ValueError as exc:
        assert "requires_core must be a boolean" in str(exc)
    else:
        raise AssertionError("non-boolean requires_core was accepted")


def test_v3_activation_and_lab_verification_do_not_import_core(tmp_path):
    env = {**os.environ, "FPG_LAB_HOME": str(tmp_path)}
    script = """
import sys
from fpg_lab.workspace_manager.discovery import discover
from fpg_lab.workspace_manager.worker import activate
workspace = next(item for item in discover() if item.id == 'v3')
assert workspace.requires_core is False
activate(workspace)
assert 'fpg_core' not in sys.modules
from infrastructure.evaluation.verify import verify
verify()
assert 'fpg_core' not in sys.modules
"""
    subprocess.run([sys.executable, "-E", "-c", script], cwd=SOURCE_ROOT, env=env, check=True)
    result = subprocess.run(
        [sys.executable, "-m", "fpg_lab", "workspace", "v3", "core-path"],
        cwd=SOURCE_ROOT, env=env, capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert "does not use FPG Core" in result.stderr


def test_active_work_prevents_shutdown():
    registry = Activity()
    completed = Event()
    with ThreadPoolExecutor(max_workers=1) as executor:
        try:
            registry.submit(executor, completed.wait)
            assert not registry.close_if_idle()
        finally:
            completed.set()
    assert registry.close_if_idle()


def test_legacy_runs_are_copied_on_first_read(tmp_path):
    original = tmp_path / "data/m_series/ma2/runs/1"
    write_snapshot(original, {"profile": "legacy"}, {"cases": []}, {"status": "completed"})
    env = {**os.environ, "FPG_LAB_HOME": str(tmp_path)}

    def history(experiment):
        return json.loads(subprocess.check_output(
            [sys.executable, "-m", "fpg_lab", "runs", experiment],
            cwd=SOURCE_ROOT, env=env,
        ))

    assert history("v2/p03a") == []
    assert history("v1/ma2")[0]["run_id"] == "1"
    migrated = tmp_path / "data/v1/m_series/ma2/runs/1"
    assert (original / "results.zlib").read_bytes() == (migrated / "results.zlib").read_bytes()
    write_snapshot(migrated, {}, {}, {"status": "updated"})
    assert history("v1/ma2")[0]["status"] == "updated"
    assert b"completed" in (original / "metadata.json").read_bytes()


def test_ma2_and_p03a_prepare_the_same_baseline_in_distinct_processes(tmp_path):
    script = """
import json
import sys
from importlib import import_module
from fpg_lab.workspace_manager.discovery import discover, find_experiment
from fpg_lab.workspace_manager.worker import activate

workspace, experiment = find_experiment(discover(), sys.argv[1])
activate(workspace)
import fpg_core
from pathlib import Path
assert Path(fpg_core.__file__).resolve() == workspace.path / "core/fpg_core/__init__.py"
store = import_module(f"{experiment.module}.storage").Store()
pipeline = import_module(f"{experiment.module}.pipeline")
profiles, presets = store.profiles(), store.presets()
snapshots = []
for preset in presets.values():
    snapshot = pipeline.prepare_generation(
        preset, profiles["research-default"], random_seed=42,
        refinement_rounds=1, refinement_choice="b",
    )
    snapshot.pop("preprocessing_duration_ms")
    snapshots.append(snapshot)
print(json.dumps([profiles, presets, snapshots], sort_keys=True))
"""
    results = [subprocess.check_output(
        [sys.executable, "-E", "-c", script, reference],
        cwd=SOURCE_ROOT, env={**os.environ, "FPG_LAB_HOME": str(tmp_path)}, text=True,
    ) for reference in ("v1/ma2", "v2/p03a")]
    assert json.loads(results[0]) == json.loads(results[1])


def test_worker_reuse_switch_and_shutdown(monkeypatch, tmp_path):
    monkeypatch.setenv("FPG_LAB_HOME", str(tmp_path))
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    workspaces = {workspace.id: workspace for workspace in discover()}
    v1, v2 = workspaces["v1"], workspaces["v2"]
    manager = WorkspaceManager("http://127.0.0.1:8080/")
    try:
        url = manager.open(v1, "/experiments/ma2")
        first = manager._server.process
        with urlopen(url, timeout=10) as page:
            html = page.read().decode()
            assert "M-A-2 - Setup" in html
            assert "http://127.0.0.1:8080/" in html
        manager.open(v1, "/experiments/t02a")
        assert manager._server.process is first
        url = manager.open(v2, "/experiments/p03a")
        assert first.poll() == 0
        second = manager._server.process
        with urlopen(url, timeout=10) as page:
            assert "P-03-A - Setup" in page.read().decode()
    finally:
        manager.close()
    assert second.poll() == 0
