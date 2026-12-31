"""Transport-independent AI communication for the V3 evaluation workspace."""

from functools import wraps

from .context import TaskContext, create_task_context
from .contracts import CommunicationError, OperationStatus, Response, SCHEMA_VERSION
from .candidate_format import get_candidate_format as _get_candidate_format
from .catalogue import Capability, capabilities_json, get_capabilities, get_capability
from .derived import get_area_budget as _get_area_budget, get_room_dimensions as _get_room_dimensions
from .knowledge import (
    get_architectural_rules as _get_architectural_rules,
    get_opening_requirements as _get_opening_requirements,
    get_quality_preferences as _get_quality_preferences,
    get_task_context as _get_task_context,
)


def _guard(capability: str, operation):
    @wraps(operation)
    def call(context: TaskContext, *args, **kwargs):
        try:
            return operation(context, *args, **kwargs)
        except Exception:
            return Response(
                capability,
                context.id,
                OperationStatus.INTERNAL_ERROR,
                error=CommunicationError("internal_error", "Capability execution failed."),
            )

    return call


get_architectural_rules = _guard("get_architectural_rules", _get_architectural_rules)
get_area_budget = _guard("get_area_budget", _get_area_budget)
get_candidate_format = _guard("get_candidate_format", _get_candidate_format)
get_opening_requirements = _guard("get_opening_requirements", _get_opening_requirements)
get_quality_preferences = _guard("get_quality_preferences", _get_quality_preferences)
get_room_dimensions = _guard("get_room_dimensions", _get_room_dimensions)
get_task_context = _guard("get_task_context", _get_task_context)

__all__ = [
    "CommunicationError",
    "Capability",
    "OperationStatus",
    "Response",
    "SCHEMA_VERSION",
    "TaskContext",
    "capabilities_json",
    "create_task_context",
    "get_architectural_rules",
    "get_area_budget",
    "get_capabilities",
    "get_capability",
    "get_candidate_format",
    "get_opening_requirements",
    "get_quality_preferences",
    "get_room_dimensions",
    "get_task_context",
]
