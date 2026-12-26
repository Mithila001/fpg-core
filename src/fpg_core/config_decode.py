"""Small standard-library decoder for typed Core configuration dataclasses."""

from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from enum import Enum
from math import isfinite
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints


def is_finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def validate_portable_settings(value: object) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float:
        if not isfinite(value):
            raise ValueError("Configuration numbers must be finite")
        return
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("Configuration object keys must be strings")
        for item in value.values():
            validate_portable_settings(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            validate_portable_settings(item)
        return
    raise TypeError(f"Unsupported configuration setting: {type(value).__name__}")


def decode_dataclass(model: type, payload: object):
    if not is_dataclass(model) or not isinstance(payload, Mapping):
        raise TypeError(f"Expected an object for {model.__name__}")
    if any(not isinstance(key, str) for key in payload):
        raise TypeError("Configuration object keys must be strings")
    hints = get_type_hints(model)
    values = {}
    known = {item.name for item in fields(model) if item.init}
    unknown = payload.keys() - known
    if unknown:
        raise ValueError(f"Unknown {model.__name__} fields: {', '.join(sorted(unknown))}")
    for item in fields(model):
        if item.init and item.name in payload:
            values[item.name] = _decode(hints[item.name], payload[item.name])
    return model(**values)


def _decode(annotation: Any, value: Any):
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin in (Union, UnionType):
        if value is None and type(None) in args:
            return None
        errors = []
        for option in args:
            if option is type(None):
                continue
            try:
                return _decode(option, value)
            except (TypeError, ValueError) as exc:
                errors.append(exc)
        raise ValueError(f"Value does not match {annotation}: {errors[-1]}")
    if origin is Literal:
        if not any(type(value) is type(option) and value == option for option in args):
            raise ValueError(f"Expected one of {args!r}")
        return value
    if origin is tuple:
        if not isinstance(value, (list, tuple)):
            raise TypeError("Expected an array")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_decode(args[0], item) for item in value)
        if len(value) != len(args):
            raise ValueError("Array has the wrong length")
        return tuple(_decode(kind, item) for kind, item in zip(args, value, strict=True))
    if origin in (list, set, frozenset):
        if not isinstance(value, (list, tuple, set, frozenset)):
            raise TypeError("Expected an array")
        result = (_decode(args[0], item) for item in value)
        return origin(result)
    if origin in (dict, Mapping):
        if not isinstance(value, Mapping):
            raise TypeError("Expected an object")
        return {_decode(args[0], key): _decode(args[1], item) for key, item in value.items()}
    if annotation in (Any, object):
        raise TypeError("Untyped configuration values require a feature decoder")
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return annotation(value)
    if isinstance(annotation, type) and is_dataclass(annotation):
        return decode_dataclass(annotation, value)
    if annotation is bool:
        if type(value) is not bool:
            raise TypeError("Expected a boolean")
        return value
    if annotation is int:
        if type(value) is not int:
            raise TypeError(f"Expected {annotation.__name__}")
        return value
    if annotation is float:
        if type(value) not in (int, float) or not is_finite_number(value):
            raise TypeError("Expected a finite number")
        return float(value)
    if annotation is str:
        if type(value) is not str:
            raise TypeError("Expected a string")
        return value
    raise TypeError(f"Unsupported configuration type: {annotation!r}")
