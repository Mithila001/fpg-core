from __future__ import annotations

from dataclasses import replace

from tests.flows.scenario import (
    build_candidate_circulation_config,
    build_candidate_scoring_config,
    build_candidate_search_config,
    build_preprocessing_config,
    build_preprocessing_request,
)

from fpg_core.candidate_circulation import (
    CandidateCirculationError,
    CandidateCirculationRequest,
    refine_candidate_circulation,
)
from fpg_core.candidate_scoring import (
    CandidateScoringRequest,
    create_default_registry,
    evaluate_candidate,
)
from fpg_core.candidate_search import (
    CandidateSearchRequest,
    build_candidate_search_targets,
    search_candidates,
)
from fpg_core.floor_plan_preprocessing import (
    prepare_generation_input,
)


def test_candidate_flow_public_contracts_connect() -> None:
    preprocessing = prepare_generation_input(
        build_preprocessing_request(180.0, 160.0),
        config=build_preprocessing_config(),
        include_details=True,
    )
    assert preprocessing.details is not None
    prepared = preprocessing.result

    circulation_config = build_candidate_circulation_config()

    def score(candidate):
        try:
            circulation = refine_candidate_circulation(
                CandidateCirculationRequest(candidate), config=circulation_config
            ).result
            if circulation.outcome_message is not None:
                return -1e9
            cleaned = circulation.candidate
            prepared.generation_spec_for_candidate(cleaned)
        except (CandidateCirculationError, ValueError):
            return -1e9
        return -sum(float(point.x) + float(point.y) for point in candidate.points)

    search_config = replace(build_candidate_search_config(), trial_count=100)
    search = search_candidates(
        CandidateSearchRequest(
            targets=build_candidate_search_targets(prepared.generation_spec),
            grid=prepared.candidate_grid,
            hallway_room_count_range=prepared.hallway_room_count_range,
        ),
        evaluator=score,
        config=search_config,
        include_details=True,
    )
    assert search.details is not None

    circulation = refine_candidate_circulation(
        CandidateCirculationRequest(
            candidate=search.result.candidate,
        ),
        config=circulation_config,
        include_details=True,
    )
    assert circulation.details is not None, circulation.result.outcome_message

    candidate = circulation.result.candidate
    specification = prepared.generation_spec_for_candidate(candidate)
    scoring = evaluate_candidate(
        CandidateScoringRequest(
            specification=specification,
            candidate=candidate,
            hallway_classifications=circulation.result.hallway_classifications,
        ),
        registry=create_default_registry(),
        config=build_candidate_scoring_config(),
        include_details=True,
    )

    assert 0.0 <= scoring.result.total_score <= 100.0
    assert scoring.result.evaluator_results
