"""Versioned, transport-independent response contracts for AI capabilities."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from types import MappingProxyType
from typing import Any, Generic, TypeVar
from decimal import Decimal


SCHEMA_VERSION = 1
T = TypeVar("T")


class OperationStatus(StrEnum):
    OK = "ok"
    INVALID_INPUT = "invalid_input"
    UNAVAILABLE = "unavailable"
    PARTIAL = "partial"
    RESOURCE_LIMIT = "resource_limit"
    INTERNAL_ERROR = "internal_error"


@dataclass(frozen=True, slots=True)
class CommunicationError:
    code: str
    message: str
    fields: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Response(Generic[T]):
    capability: str
    context_id: str
    status: OperationStatus
    data: T | None = None
    limitations: tuple[str, ...] = ()
    error: CommunicationError | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.capability or not self.context_id:
            raise ValueError("responses require a capability and trusted context identifier")
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"unsupported communication schema version: {self.schema_version}")
        failed = self.status in {
            OperationStatus.INVALID_INPUT,
            OperationStatus.RESOURCE_LIMIT,
            OperationStatus.INTERNAL_ERROR,
        }
        if failed != (self.error is not None):
            raise ValueError("failed responses require one structured error; successful responses omit it")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe public representation with omitted optional fields."""
        result: dict[str, Any] = {
            "schema_version": self.schema_version,
            "capability": self.capability,
            "context_id": self.context_id,
            "status": self.status.value,
        }
        if self.data is not None:
            result["data"] = _json_value(self.data)
        if self.limitations:
            result["limitations"] = list(self.limitations)
        if self.error is not None:
            error = {"code": self.error.code, "message": self.error.message}
            if self.error.fields:
                error["fields"] = list(self.error.fields)
            result["error"] = error
        return result


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError("public responses cannot contain non-finite numbers")
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("public responses cannot contain non-finite numbers")
        return float(value)
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, MappingProxyType):
        value = dict(value)
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("public response object keys must be strings")
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if hasattr(value, "__dataclass_fields__"):
        return {
            key: _json_value(getattr(value, key))
            for key in value.__dataclass_fields__
        }
    raise TypeError(f"unsupported public response value: {type(value).__name__}")
