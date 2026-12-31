"""Transport-independent AI communication for the V3 evaluation workspace."""

from functools import wraps
from inspect import signature
import logging
from dataclasses import replace

from .context import TaskContext, create_task_context
from .contracts import (
    AreaBudgetData, CandidateFormatData, CommunicationError, ConnectivityData,
    EvaluationDetailsData, EvaluationFeedbackData, OpeningOpportunitiesData,
    OpeningRequirementsData, OperationStatus, PartialCandidateData, Response,
    RoomDimensionsData, RuleListData, SCHEMA_VERSION, TaskContextData,
)
from .candidate_format import get_candidate_format as _get_candidate_format
from .catalogue import Capability, InputField, capabilities_json, get_capabilities, get_capability
from .derived import get_area_budget as _get_area_budget, get_room_dimensions as _get_room_dimensions
from .partial_analysis import analyze_partial_candidate as _analyze_partial_candidate
from .assistance import get_connectivity as _get_connectivity, get_opening_opportunities as _get_opening_opportunities
from .evaluation import evaluate_candidate as _evaluate_candidate, get_evaluation_details as _get_evaluation_details
from .knowledge import (
    get_architectural_rules as _get_architectural_rules,
    get_opening_requirements as _get_opening_requirements,
    get_quality_preferences as _get_quality_preferences,
    get_task_context as _get_task_context,
)


def _guard(capability: str, operation):
    operation_signature = signature(operation)

    @wraps(operation)
    def call(context: TaskContext, *args, **kwargs):
        try:
            operation_signature.bind(context, *args, **kwargs)
        except TypeError:
            return Response(
                capability, context.id, OperationStatus.INVALID_INPUT,
                error=CommunicationError("invalid_input", "Capability arguments are malformed or unsupported."),
            )
        try:
            response = operation(context, *args, **kwargs)
        except Exception:
            logging.getLogger(__name__).exception("AI communication capability %s failed", capability)
            return Response(
                capability,
                context.id,
                OperationStatus.INTERNAL_ERROR,
                error=CommunicationError("internal_error", "Capability execution failed."),
            )
        try:
            response.to_dict()
        except Exception:
            logging.getLogger(__name__).exception("AI communication capability %s returned unserializable data", capability)
            return Response(
                capability, context.id, OperationStatus.INTERNAL_ERROR,
                error=CommunicationError("internal_error", "Capability execution failed."),
            )
        if response.status is OperationStatus.INVALID_INPUT and response.error is not None:
            response = replace(response, error=replace(response.error, code="invalid_input"))
        return response

    return call


get_architectural_rules = _guard("get_architectural_rules", _get_architectural_rules)
analyze_partial_candidate = _guard("analyze_partial_candidate", _analyze_partial_candidate)
get_area_budget = _guard("get_area_budget", _get_area_budget)
get_candidate_format = _guard("get_candidate_format", _get_candidate_format)
get_opening_requirements = _guard("get_opening_requirements", _get_opening_requirements)
get_quality_preferences = _guard("get_quality_preferences", _get_quality_preferences)
get_room_dimensions = _guard("get_room_dimensions", _get_room_dimensions)
get_task_context = _guard("get_task_context", _get_task_context)
get_opening_opportunities = _guard("get_opening_opportunities", _get_opening_opportunities)
get_connectivity = _guard("get_connectivity", _get_connectivity)
evaluate_candidate = _guard("evaluate_candidate", _evaluate_candidate)
get_evaluation_details = _guard("get_evaluation_details", _get_evaluation_details)

__all__ = [
    "CommunicationError",
    "AreaBudgetData",
    "CandidateFormatData",
    "Capability",
    "ConnectivityData",
    "EvaluationDetailsData",
    "EvaluationFeedbackData",
    "InputField",
    "OpeningOpportunitiesData",
    "OpeningRequirementsData",
    "OperationStatus",
    "PartialCandidateData",
    "Response",
    "RoomDimensionsData",
    "RuleListData",
    "SCHEMA_VERSION",
    "TaskContextData",
    "TaskContext",
    "analyze_partial_candidate",
    "capabilities_json",
    "create_task_context",
    "get_architectural_rules",
    "get_connectivity",
    "get_evaluation_details",
    "evaluate_candidate",
    "get_area_budget",
    "get_capabilities",
    "get_capability",
    "get_candidate_format",
    "get_opening_requirements",
    "get_opening_opportunities",
    "get_quality_preferences",
    "get_room_dimensions",
    "get_task_context",
]
