"""Small, standard-library development toolkit. Run with the intended Python."""
import argparse
import bz2
import gzip
import importlib
import inspect
import itertools
import json
import lzma
import os
import platform
import subprocess
import sys
import traceback
import tomllib
import zlib
from dataclasses import fields, is_dataclass
from enum import Enum
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def inside(path):
    path = Path(path).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("Path must remain inside the repository")
    return path


def emit(value):
    print(json.dumps(value, indent=2, ensure_ascii=True, default=str))


def git(*args):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], text=True, encoding="utf-8",
        errors="replace", timeout=15
    ).strip()


def inspect_object(value, depth=2, limit=8):
    """Return a bounded structural summary without evaluating properties."""
    if not 0 <= depth <= 6 or not 1 <= limit <= 50:
        raise ValueError("depth must be 0..6 and limit 1..50")
    budget = 500

    def visit(obj, remaining, ancestors):
        nonlocal budget
        budget -= 1
        result = {"type": type(obj).__name__}
        if budget < 0:
            return {"truncated": True}
        if isinstance(obj, Enum):
            result["member"] = obj.name
            return result
        if isinstance(obj, (str, bytes)):
            result["length"] = len(obj)
            return result
        if obj is None or isinstance(obj, (bool, int, float, complex)):
            return result
        if id(obj) in ancestors:
            result["cycle"] = True
            return result
        if isinstance(obj, (list, tuple, set, frozenset)):
            result["length"] = len(obj)
            if remaining:
                result["items"] = [visit(v, remaining - 1, ancestors | {id(obj)})
                                   for v in itertools.islice(obj, limit)]
                result["omitted"] = max(0, len(obj) - limit)
            return result
        if isinstance(obj, dict):
            entries = obj
        elif is_dataclass(obj) and not isinstance(obj, type):
            entries = {f.name: getattr(obj, f.name) for f in fields(obj)} if remaining else {}
        elif not isinstance(obj, type) and hasattr(obj, "__dict__"):
            entries = vars(obj)
        else:
            return result
        result["length"] = len(entries)
        if remaining:
            result["fields"] = {
                str(k): visit(v, remaining - 1, ancestors | {id(obj)})
                for k, v in itertools.islice(entries.items(), limit)
            }
            result["omitted"] = max(0, len(entries) - limit)
        return result

    return visit(value, depth, set())


def read_data(path):
    raw = path.read_bytes()
    suffix = path.suffix.lower()
    try:
        if suffix == ".gz" or raw.startswith(b"\x1f\x8b"):
            raw = gzip.decompress(raw)
        elif suffix == ".bz2" or raw.startswith(b"BZh"):
            raw = bz2.decompress(raw)
        elif suffix in (".xz", ".lzma") or raw.startswith(b"\xfd7zXZ\x00"):
            raw = lzma.decompress(raw)
        elif suffix == ".zlib":
            raw = zlib.decompress(raw)
        return json.loads(raw.decode("utf-8-sig"))
    except (ValueError, OSError, EOFError, zlib.error, lzma.LZMAError) as exc:
        raise ValueError(f"Cannot decode {path.name} as JSON or supported compressed JSON") from exc


def select_pointer(value, pointer):
    if not pointer:
        return value
    if not pointer.startswith("/"):
        raise ValueError("JSON Pointer must start with /")
    current = ""
    for part in pointer[1:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(value, list):
                if not key.isascii() or not key.isdecimal() or (len(key) > 1 and key[0] == "0"):
                    raise ValueError("Expected a nonnegative array index")
                value = value[int(key)]
            else:
                value = value[key]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            available = (list(itertools.islice(value, 20)) if isinstance(value, dict)
                         else f"array length {len(value)}" if isinstance(value, list)
                         else type(value).__name__)
            raise ValueError(f"At {current or '/'}: cannot select {key!r}; available: {available}") from exc
        current += "/" + part
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cwd", default=".", help="Repository-relative execution directory")
    parser.add_argument("--python-path", action="append", default=[], help="Extra import directory relative to --cwd; repeat in priority order")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("environment")
    commands.add_parser("repository")
    data = commands.add_parser("data", help="Inspect JSON or gzip, zlib, bzip2, XZ/LZMA compressed JSON")
    data.add_argument("file")
    data.add_argument("--pointer", default="", help="JSON Pointer, e.g. /cases/0")
    data.add_argument("--depth", type=int, choices=range(0, 7), default=2)
    data.add_argument("--limit", type=int, choices=range(1, 51), default=8)
    data.add_argument("--value", action="store_true", help="Show selected value (bounded)")
    module = commands.add_parser("module", help="Import and inspect a Python module")
    module.add_argument("name")
    module.add_argument("--member")
    run = commands.add_parser("run", help="Run Python using this interpreter")
    mode = run.add_mutually_exclusive_group(required=True)
    mode.add_argument("--code")
    mode.add_argument("--module")
    mode.add_argument("--script")
    run.add_argument("--timeout", type=int, default=60)
    run.add_argument("args", nargs=argparse.REMAINDER)
    check = commands.add_parser("check", help="Run focused Ruff and mypy checks")
    check.add_argument("--target", required=True, help="core, lab, or a Lab workspace ID (e.g. v1, v2)")
    check.add_argument("--ruff-only", action="store_true", help="Run Ruff only")
    check.add_argument("--mypy-only", action="store_true", help="Run mypy only")
    check.add_argument("--timeout", type=int, default=120)
    check.add_argument("files", nargs="+", help="Python files relative to the selected project")
    args = parser.parse_args()
    os.chdir(inside(ROOT / args.cwd))
    paths = [str(inside(p)) for p in args.python_path]
    for p in paths:
        if not Path(p).is_dir():
            raise ValueError(f"Import directory does not exist: {p}")
    paths = list(dict.fromkeys([*paths, str(Path.cwd()), str(Path(__file__).resolve().parent)]))
    sys.path[:] = paths + [p for p in sys.path if p not in paths]
    if args.command == "environment":
        emit({"os": platform.platform(), "python": sys.version,
              "executable": sys.executable, "prefix": sys.prefix,
              "base_prefix": sys.base_prefix, "cwd": str(Path.cwd()),
              "repository": str(ROOT), "import_paths": sys.path})
    elif args.command == "repository":
        emit({"root": str(ROOT), "branch": git("branch", "--show-current"),
              "head": git("rev-parse", "HEAD"),
              "status": git("status", "--short")})
    elif args.command == "data":
        path = inside(args.file)
        value = select_pointer(read_data(path), args.pointer)
        if args.value:
            print(json.dumps(value, ensure_ascii=True)[:8000])
        else:
            emit(inspect_object(value, args.depth, args.limit))
    elif args.command == "module":
        try:
            obj = importlib.import_module(args.name)
        except ImportError as exc:
            raise ImportError(f"Cannot import {args.name!r}; interpreter={sys.executable}; cwd={Path.cwd()}; import paths={sys.path}") from exc
        if args.member:
            for part in args.member.split("."):
                try:
                    obj = getattr(obj, part)
                except AttributeError as exc:
                    raise AttributeError(f"Missing member {part!r}; available: {[n for n in dir(obj) if not n.startswith(chr(95))][:30]}") from exc
        members = []
        for name, member in vars(obj).items() if hasattr(obj, "__dict__") else []:
            if name.startswith("_") or not (inspect.isfunction(member) or inspect.isclass(member)):
                continue
            try:
                signature = str(inspect.signature(member))
            except (ValueError, TypeError):
                signature = None
            members.append({"name": name, "signature": signature})
        try:
            signature = str(inspect.signature(obj))
        except (ValueError, TypeError):
            signature = None
        emit({"name": args.name, "member": args.member,
              "file": inspect.getfile(obj) if inspect.ismodule(obj) or inspect.isclass(obj) or inspect.isfunction(obj) else None,
              "signature": signature, "members": members[:100]})
    elif args.command == "run":
        if args.timeout <= 0:
            raise ValueError("Timeout must be positive")
        command = [sys.executable]
        if args.code is not None:
            command += ["-c", args.code]
        elif args.module is not None:
            command += ["-m", args.module]
        else:
            command += [str(inside(args.script))]
        extra = args.args
        if extra and extra[0] == "--":
            extra = extra[1:]
        inherited = os.environ.get("PYTHONPATH")
        pythonpath = os.pathsep.join(paths + ([inherited] if inherited else []))
        return subprocess.run(command + extra, timeout=args.timeout,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8",
                                   "PYTHONPATH": pythonpath}).returncode
    elif args.command == "check":
        if args.timeout <= 0:
            raise ValueError("Timeout must be positive")
        if args.ruff_only and args.mypy_only:
            raise ValueError("Choose at most one of --ruff-only and --mypy-only")
        lab = ROOT / "fpg-lab"
        workspaces = lab / "workspaces"
        target = "v2" if args.target == "v2-core" else args.target
        project = ROOT if target == "core" else lab
        workspace = None
        if target not in ("core", "lab"):
            if Path(target).name != target or target in (".", ".."):
                raise ValueError("Expected a Lab workspace ID")
            workspace = inside(workspaces / target)
            if (workspace.parent != workspaces.resolve()
                    or not (workspace / "workspace.toml").is_file()):
                raise ValueError(f"Unknown or unsupported Lab workspace: {target}")
            with (workspace / "workspace.toml").open("rb") as stream:
                requires_core = tomllib.load(stream).get("requires_core", True)
            if requires_core and not (workspace / "core" / "fpg_core" / "__init__.py").is_file():
                raise ValueError(f"Missing Core snapshot for workspace: {target}")
        interpreter = project / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not interpreter.is_file():
            raise FileNotFoundError(f"Interpreter not found for {args.target}: {interpreter}")
        config = project / "pyproject.toml"
        target_root = workspace or project
        files = [str(inside(project / name)) for name in args.files]
        for path in files:
            file = Path(path)
            if (not file.is_relative_to(target_root)
                    or (target == "core" and file.is_relative_to(lab))
                    or (target == "lab" and file.is_relative_to(workspaces))):
                raise ValueError(f"File must remain inside the {target} source: {path}")
            if not file.is_file() or file.suffix != ".py":
                raise ValueError(f"Expected an existing Python file: {path}")
        tools = (["ruff"] if args.ruff_only else ["mypy"] if args.mypy_only
                 else ["ruff", "mypy"])
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        # Core-independent workspaces (e.g. v3) import their own infrastructure
        # directly; do not substitute Main Core or another workspace snapshot.
        if workspace is not None:
            search_paths = [workspace / "core", workspace] if requires_core else [workspace]
        else:
            search_paths = [ROOT / "src"]
        if project == lab:
            search_paths.append(lab / "src")
        env["MYPYPATH"] = os.pathsep.join(map(str, search_paths))
        env.pop("PYTHONPATH", None)
        print(f"Target: {target}\nInterpreter: {interpreter}\nConfiguration: {config}"
              f"\nMYPYPATH: {env['MYPYPATH']}\nFiles: {len(files)}", flush=True)
        failed = False
        for tool in tools:
            command = [str(interpreter), "-m", tool]
            if tool == "ruff":
                command += ["check", "--config", str(config), "--output-format", "concise"]
            else:
                command += ["--config-file", str(config), "--no-error-summary"]
            if tool == "mypy" and workspace is not None:
                command += ["--no-incremental"]
            command += files
            print(f"[{target} {tool}] {' '.join(command[1:])}", flush=True)
            try:
                result = subprocess.run(command, cwd=project, env=env, text=True,
                                        encoding="utf-8", errors="replace",
                                        capture_output=True, timeout=args.timeout)
            except subprocess.TimeoutExpired:
                print(f"{tool} timed out after {args.timeout}s", file=sys.stderr)
                print(f"{tool}: TIMEOUT", flush=True)
                failed = True
                continue
            if result.stdout:
                print(result.stdout, end="")
            if result.stderr:
                print(result.stderr, end="", file=sys.stderr)
            print(f"{tool}: {'FAIL' if result.returncode else 'PASS'}", flush=True)
            if result.returncode:
                if "No module named" in result.stderr:
                    print(f"{tool} is missing from {interpreter}", file=sys.stderr)
                failed = True
        return 1 if failed else 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
