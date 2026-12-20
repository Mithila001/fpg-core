
"""Run the Windows milestone in an isolated artifact directory."""

from importlib import import_module
import argparse
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume", type=Path, help="Existing milestone directory")
    args = parser.parse_args()
    target = args.resume or Path("runs") / f"t03a-milestone-1-{datetime.now():%Y%m%d-%H%M%S}"
    summary = target / "verification.json"
    if args.resume:
        results = json.loads(summary.read_text(encoding="utf-8"))
        results.pop("error", None)
    else:
        target.mkdir(parents=True)
        results = {"stages": {}}
    results["status"] = "running"
    print(f"Verification output: {target}", flush=True)
    try:
        for name in ("fpg_core", "gymnasium", "numpy", "optuna", "ortools", "pydantic", "pytest", "shapely",
                     "stable_baselines3", "torch"):
            import_module(name)
        workflow = ["-m", "fpg_training.t03a"]
        commands = {"tests": ["-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_t03a.py"]}
        commands.update({name: [*workflow, name, "--development", "--config", "configs/t03a-smoke.toml",
                                "--output", str(target / name)]
                         for name in ("catalogue", "benchmark", "single-trial", "optimization")})
        for stage, args in commands.items():
            if results["stages"].get(stage) == "passed":
                print(f"{stage}: already passed", flush=True)
                continue
            log = target / f"{stage}.log"
            print(f"{stage}: {log}", flush=True)
            with log.open("a", encoding="utf-8") as stream:
                subprocess.run([sys.executable, "-u", *args], check=True, stdout=stream,
                               stderr=subprocess.STDOUT, timeout=180)
            results["stages"][stage] = "passed"
            summary.write_text(json.dumps(results, indent=2), encoding="utf-8")
        trial = target / "optimization"
        report = json.loads((trial / "report.json").read_text(encoding="utf-8"))
        assert report["trials"][0]["state"] == "COMPLETE"
        assert (trial / report["selection"]["checkpoint"]).is_file()
        evaluation, = report["evaluation"].values()
        assert evaluation["completed"] == evaluation["planned"] == 6
        assert all(not row["errors"] for row in evaluation["comparisons"].values())
        assert report["split_counts"] == {"train": 12, "validation": 2}
        results["solver_summary"] = evaluation["comparisons"]
        results["status"] = "passed"
    except (Exception, KeyboardInterrupt) as exc:
        results["status"] = "failed"
        results["error"] = str(exc)
        raise
    finally:
        summary.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"{results['status']}: {summary}", flush=True)


if __name__ == "__main__":
    main()
