"""Run unchanged project regression tests with selected research variants.

Each variant gets a fresh process pinned away from benchmark CPUs when possible,
and all pytest temporary
files, XML, stdout/stderr and summary outputs stay inside this audit directory.
The candidate implementations and production tests are not edited.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[7]
TESTS = (
    "tests/floor_plan_solver/test_exposure.py",
    "tests/floor_plan_solver/test_fully_shared_wall.py",
    "tests/floor_plan_solver/test_optional_hallways.py",
    "tests/floor_plan_solver/test_center_hint.py",
    "tests/floor_plan_solver/test_infeasibility_analysis.py",
    "tests/floor_plan_solver/test_room_orientation.py",
    "tests/floor_plan_solver/test_bathroom_hallway_shared_wall.py",
    "fpg-lab/src/fpg_lab/experiments/m_series/ma1/tests/test_ma1_special_shapes.py",
    "fpg-lab/src/fpg_lab/experiments/m_series/ma1/tests/test_ma1_optional_inventory.py",
)
VARIANTS = (
    "geometry:projection_compact_cached",
    "contact:shared_contacts",
    "hard:route_hull+soft:ceil_both",
    "hard:area_table",
)


def affinity_target():
    if hasattr(os, "sched_getaffinity") and hasattr(os, "sched_setaffinity"):
        available = sorted(os.sched_getaffinity(0))
        return available[2:3] or available[:1]
    return None


def child(variant, output):
    target = affinity_target()
    if target is not None:
        os.sched_setaffinity(0, target)
    import pytest
    from benchmark import install_variant
    restore = install_variant(variant)
    try:
        return int(pytest.main([
            "-q", "-p", "no:cacheprovider",
            "--basetemp", str(output / "tmp"),
            "--junitxml", str(output / "junit.xml"),
            *TESTS,
        ]))
    finally:
        restore()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--child")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    os.chdir(REPO)
    if args.child:
        args.output.mkdir(parents=True, exist_ok=True)
        raise SystemExit(child(args.child, args.output))
    rows = []
    root = HERE / "regression_runs"
    root.mkdir(exist_ok=True)
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    for index, variant in enumerate(VARIANTS, 1):
        output = root / f"variant_{index}"
        output.mkdir(exist_ok=True)
        command = [sys.executable, str(Path(__file__).resolve()),
                   "--child", variant, "--output", str(output)]
        started = perf_counter()
        with (output / "pytest.log").open("w") as stream:
            process = subprocess.run(command, env=env, cwd=REPO,
                                     stdout=stream, stderr=subprocess.STDOUT,
                                     timeout=180)
        row = {"variant": variant, "exit_code": process.returncode,
               "wall_seconds": perf_counter() - started, "cpu_affinity": affinity_target(),
               "command": command, "tests": list(TESTS),
               "log": str((output / "pytest.log").relative_to(HERE)),
               "candidate_sha256": {}}
        for token in variant.split("+"):
            file = HERE / (token.split(":")[0] + "_candidates.py")
            row["candidate_sha256"][file.name] = hashlib.sha256(file.read_bytes()).hexdigest()
        xml = output / "junit.xml"
        if xml.exists():
            tree = ET.parse(xml)
            suites = list(tree.getroot().iter("testsuite"))
            for key in ("tests", "failures", "errors", "skipped"):
                row[key + "_count"] = sum(int(s.attrib.get(key, 0)) for s in suites)
            row["passed_count"] = (row["tests_count"] - row["failures_count"]
                                   - row["errors_count"] - row["skipped_count"])
            row["by_file"] = {}
            for case in tree.getroot().iter("testcase"):
                cls = case.attrib.get("classname", "unknown")
                counts = row["by_file"].setdefault(cls, {"passed": 0, "failed": 0, "skipped": 0})
                key = "failed" if any(case.find(x) is not None for x in ("failure", "error")) else (
                    "skipped" if case.find("skipped") is not None else "passed"
                )
                counts[key] += 1
        rows.append(row)
        (HERE / "regression_checks.json").write_text(json.dumps({
            "scope": "Existing test compatibility; these durations are not performance benchmarks.",
            "production_sources_modified": False,
            "pytest_plugin_autoload": False,
            "variants": rows,
        }, indent=2) + "\n")
        print(json.dumps({k: v for k, v in row.items() if k in (
            "variant", "exit_code", "wall_seconds", "tests_count", "passed_count",
            "failures_count", "errors_count", "skipped_count", "log",
        )}), flush=True)
    return int(any(row["exit_code"] or row.get("failures_count", 0)
                   or row.get("errors_count", 0) for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
