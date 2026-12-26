"""Read TOML settings and write the JSON-compatible Lab configuration subset."""

import json
import tomllib
from pathlib import Path

from .json_storage import write_bytes
from .serialization import to_jsonable
from .settings import CONFIG_DIR, LOCAL_CONFIG, workspace_local

_NULL = {"__fpg_null__": True}


def _decode(value):
    if isinstance(value, dict):
        if value.keys() == _NULL.keys() and value["__fpg_null__"] is True:
            return None
        if "__fpg_null__" in value:
            raise ValueError("Invalid reserved TOML null marker")
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


def read_config(path):
    path = Path(path)
    if path.suffix == ".toml":
        return _decode(tomllib.loads(path.read_text(encoding="utf-8-sig")))
    if path.suffix == ".json":
        # Portable input documents and Phase 1 local settings.
        return json.loads(path.read_text(encoding="utf-8-sig"))
    raise ValueError(f"Expected TOML or JSON configuration: {path}")


def _key(value):
    return json.dumps(value, ensure_ascii=False).replace(chr(127), "\\u007f")


def _literal(value):
    if value is None:
        return "{ __fpg_null__ = true }"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_literal(v)}" for k, v in value.items()) + " }"
    if isinstance(value, list):
        return "[" + ", ".join(_literal(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=False).replace(chr(127), "\\u007f")


def write_config(path, value):
    """Write only Lab's JSON-shaped values using TOML dotted assignments."""
    def lines(document, prefix=()):
        for key, item in document.items():
            if key == "__fpg_null__":
                raise ValueError("Reserved configuration key: __fpg_null__")
            parts = (*prefix, _key(key))
            if isinstance(item, dict) and item:
                yield from lines(item, parts)
            else:
                if isinstance(item, list) and any(isinstance(entry, dict) for entry in item):
                    literal = "[\n" + "".join(f"    {_literal(entry)},\n" for entry in item) + "]"
                else:
                    literal = _literal(item)
                yield f"{'.'.join(parts)} = {literal}\n"
    payload = to_jsonable(value)
    # Validate the serialized representation before replacing user settings.
    text = "".join(lines(payload))
    if _decode(tomllib.loads(text)) != payload:
        raise ValueError("Configuration cannot be represented losslessly in TOML")
    write_bytes(Path(path), text.encode("utf-8"))


def local_document(path, default=None):
    """Use the current document, importing a Phase 1 JSON file once if needed."""
    path = Path(path)
    if path.is_file():
        return read_config(path)
    previous = path.with_suffix(".json")
    if previous.is_file():
        value = read_config(previous)
        write_config(path, value)
        return value
    return read_config(default) if default is not None else None


def merge_settings(*layers):
    merged = {}
    for layer in layers:
        for key, value in layer.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = merge_settings(merged[key], value)
            else:
                merged[key] = value
    return merged


def lab_settings():
    return merge_settings(*(read_config(path) for path in (
        CONFIG_DIR / "lab.toml", LOCAL_CONFIG / "lab.toml",
    ) if path.is_file()))


def experiment_settings(experiment_dir, filename="configuration.toml", *, overrides=None):
    """Merge the named settings document across applicable scopes."""
    series_dir = experiment_dir.parent
    shared = series_dir / "series.toml"
    default = read_config(experiment_dir / filename)
    local_root = workspace_local()
    defaults = local_document(local_root / "experiment-defaults.toml") or {}
    local = local_document(local_root / experiment_dir.name / filename) or {}
    return merge_settings(
        defaults.get(filename, {}),
        read_config(shared).get(filename, {}) if shared.is_file() else {},
        default, local, overrides or {},
    )
