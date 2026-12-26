"""Small standard-library decoder for typed Core configuration dataclasses."""

from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from enum import Enum
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints


def decode_dataclass(model: type, payload: object):
    if not is_dataclass(model) or not isinstance(payload, dict):
        raise TypeError(f"Expected an object for {model.__name__}")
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
        if value not in args:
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
        if not isinstance(value, dict):
            raise TypeError("Expected an object")
        return {_decode(args[0], key): _decode(args[1], item) for key, item in value.items()}
    if annotation is Any or annotation is object:
        return value
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return annotation(value)
    if isinstance(annotation, type) and is_dataclass(annotation):
        return decode_dataclass(annotation, value)
    if annotation is bool:
        if type(value) is not bool:
            raise TypeError("Expected a boolean")
        return value
    if annotation in (int, float, str):
        if type(value) not in (int, float, str) or (annotation is int and type(value) is not int):
            raise TypeError(f"Expected {annotation.__name__}")
        return annotation(value)
    return value
