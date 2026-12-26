"""Public entry points and contracts for Candidate Search."""

from ..domain import FloorPlanGenerationSpec
from .config import CandidateSearchConfig
from .exceptions import (
    CandidateSearchConfigurationError,
    CandidateSearchError,
    CandidateSearchInputError,
    CandidateSearchStateError,
)
from .grid import build_candidate_grid
from .models import (
    CandidateEvaluator,
    CandidateSearchDetails,
    CandidateSearchRequest,
    CandidateSearchResult,
    CandidateSearchTarget,
    CandidateSuggestion,
    CandidateTrialResult,
)
from .optimizer import CandidateSearchSession, search_candidates

__all__ = [
    "CandidateSearchError",
    "CandidateSearchConfigurationError",
    "CandidateSearchInputError",
    "CandidateSearchStateError",
    "CandidateEvaluator",
    "CandidateSearchDetails",
    "CandidateSearchConfig",
    "CandidateSearchRequest",
    "CandidateSearchResult",
    "CandidateSearchSession",
    "CandidateSearchTarget",
    "CandidateSuggestion",
    "CandidateTrialResult",
    "build_candidate_grid",
    "build_candidate_search_targets",
    "search_candidates",
]


def build_candidate_search_targets(
    specification: FloorPlanGenerationSpec,
) -> tuple[CandidateSearchTarget, ...]:
    """Create one concrete Candidate Search target for every prepared room."""

    if not isinstance(specification, FloorPlanGenerationSpec):
        raise CandidateSearchInputError("specification must be a FloorPlanGenerationSpec instance.")
    return tuple(
        CandidateSearchTarget(
            room_id=room.id,
            room_type=room.room_type,
        )
        for room in specification.rooms
    )
