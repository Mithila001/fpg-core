"""Small, standard-library development toolkit. Run with the intended Python."""
import argparse
import gzip
import importlib
import inspect
import itertools
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import traceback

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


def schema(value, depth, limit):
    result = {"type": type(value).__name__}
    if isinstance(value, (dict, list)):
        result["length"] = len(value)
        if depth:
            if isinstance(value, dict):
                result["fields"] = {
                    k: schema(v, depth - 1, limit)
                    for k, v in itertools.islice(value.items(), limit)
                }
            else:
                result["items"] = [schema(v, depth - 1, limit) for v in value[:limit]]
            result["omitted"] = max(0, len(value) - limit)
    elif isinstance(value, str):
        result["length"] = len(value)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cwd", default=".", help="Repository-relative execution directory")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("environment")
    commands.add_parser("repository")
    data = commands.add_parser("data", help="Inspect JSON or gzip-compressed JSON")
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
    args = parser.parse_args()
    os.chdir(inside(ROOT / args.cwd))
    if str(Path.cwd()) not in sys.path:
        sys.path.insert(0, str(Path.cwd()))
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
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8-sig") as stream:
            value = json.load(stream)
        if args.pointer:
            if not args.pointer.startswith("/"):
                raise ValueError("JSON Pointer must start with /")
            for part in args.pointer[1:].split("/"):
                key = part.replace("~1", "/").replace("~0", "~")
                value = value[int(key)] if isinstance(value, list) else value[key]
        if args.value:
            print(json.dumps(value, ensure_ascii=True)[:8000])
        else:
            emit(schema(value, args.depth, args.limit))
    elif args.command == "module":
        obj = importlib.import_module(args.name)
        if args.member:
            for part in args.member.split("."):
                obj = getattr(obj, part)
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
        return subprocess.run(command + extra, timeout=args.timeout,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"}).returncode
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
