"""Run existing FPG checks with the owning interpreter and working directory."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]


def run(command, cwd):
    print(f"[cwd: {cwd}] {subprocess.list2cmdline([str(x) for x in command])}", flush=True)
    return subprocess.run([str(x) for x in command], cwd=cwd, check=False).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("core", "lab", "v1", "v2", "v3"))
    parser.add_argument("action", choices=("preflight", "test", "verify", "docs", "lint", "git-status"))
    parser.add_argument("--require", action="append", default=[], metavar="MODULE")
    parser.add_argument("arguments", nargs="*")
    args = parser.parse_intermixed_args()
    if args.arguments and args.action != "test":
        parser.error("Extra arguments are supported only for test.")
    cwd = ROOT if args.scope == "core" or args.action == "docs" else ROOT / "fpg-lab"
    if args.action == "git-status":
        return run(["git", "-c", f"safe.directory={ROOT.as_posix()}", "status", "--short"], ROOT)
    python = cwd / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        print(f"Missing project interpreter: {python}", file=sys.stderr)
        return 2
    modules = list(args.require)
    if cwd != ROOT:
        modules.append("fpg_lab")
    if args.action == "test":
        modules.append("pytest")
    if args.action == "lint":
        modules.append("ruff")
    if args.action == "preflight":
        modules.append("fpg_core" if cwd == ROOT else "pytest")
    probe = (
        "import importlib, sys; print(sys.executable); "
        "[importlib.import_module(name) for name in sys.argv[1:]]"
    )
    status = run([python, "-c", probe, *dict.fromkeys(modules)], cwd)
    if status:
        print("Interpreter or dependency check failed; repair the selected environment before retrying.", file=sys.stderr)
        return status
    if args.action == "preflight":
        return run(["git", "-c", f"safe.directory={ROOT.as_posix()}", "status", "--short"], ROOT)
    if args.action == "docs":
        for command in (["tools/check_docs.py"], ["tools/generate_public_api_manifest.py", "--check"]):
            status = run([python, *command], cwd)
            if status:
                return status
        return 0
    if args.action == "test":
        command = ["-m", "fpg_lab", "workspace", args.scope, "test"] if args.scope in ("v1", "v2", "v3") else ["-m", "pytest"]
        options = list(args.arguments)
        if not any(x in ("cacheprovider", "no:cacheprovider", "-pcacheprovider", "-pno:cacheprovider") for x in options):
            options.extend(["-p", "no:cacheprovider"])
        if any(x == "--basetemp" or x.startswith("--basetemp=") for x in options):
            return run([python, *command, *options], cwd)
        temp_root = cwd / ".test-tmp"
        temp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="ops-", dir=temp_root) as directory:
            basetemp = (Path(directory) / "pytest").relative_to(cwd)
            return run([python, *command, *options, "--basetemp", basetemp], cwd)
    if args.action == "verify":
        if args.scope == "core":
            parser.error("Use core docs or core test; verify is a Lab action.")
        command = ["-m", "scripts.verify_fpg_core"] if args.scope == "lab" else ["-m", "fpg_lab", "workspace", args.scope, "verify"]
        return run([python, *command], cwd)
    command = ["-m", "ruff", "check", "src", "tests", "tools"] if cwd == ROOT else ["-m", "ruff", "check", "--select", "F821,F822,F823", "src/fpg_lab", "scripts", "tests", "workspaces", "--exclude", "core", "--exclude", "docs"]
    return run([python, *command], cwd)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError as exc:
        print(f"Unable to launch command: {exc}", file=sys.stderr)
        raise SystemExit(2)
