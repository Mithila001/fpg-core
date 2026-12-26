# Candidate search, circulation, and scoring

These are **three independent features** composed by the caller. In the current full flow, candidate circulation and candidate scoring run **inside every Optuna trial**, and their numeric score is returned to the search evaluator.

## Candidate Search (`fpg_core.candidate_search`)

```python
search_input = CandidateSearchRequest(
    targets=build_candidate_search_targets(prepared.generation_spec),
    grid=prepared.candidate_grid,
    hallway_room_count_range=prepared.hallway_room_count_range,
)
search_execution = search_candidates(
    search_input, evaluator=score_one_trial,
    config=CandidateSearchConfig(trial_count=500, random_seed=42),
)
```

- Optuna/TPE chooses one global hallway count per trial and one **unique interior grid node** for each active room; no overlapping or outer-edge hint points.
- Inputs must have unique room IDs, exactly the configured maximum of hallway targets, a grid under `max_grid_node_count` (default `250_000`), and enough interior nodes.
- `CandidateSearchConfig.trial_count` defaults to `500`; `random_seed` controls sampler reproducibility, subject to compatible inputs/environment.
- Returns the best **raw** candidate, its score, and completed-trial count via `FeatureExecution`. It does not itself know how to route or score.
- `CandidateSearchSession` exposes `ask_next_trial()` / `record_score()` when incremental orchestration is needed; only one trial may be pending at once.

## Candidate Circulation (`fpg_core.candidate_circulation`)

`refine_candidate_circulation(CandidateCirculationRequest(candidate), config=config, include_details=True)` uses the candidate's **existing** grid to route configured room relationships along orthogonal neighbors. `CirculationRouteRule` may specify allowed and **required** intermediate room types; a required transit room must actually occur between endpoints. Traffic classification is recalculated across bounded routing passes (`max_routing_passes`, default `3`).

Unused hallway hints are removed first. If `HallwayConsolidationConfig.enabled`, nearby retained hallway hints can be removed only when all required routes still exist and cost growth is within `max_route_cost_increase_ratio` (default `0.15` from the post-unused-removal baseline). `minimum_separation_grid_steps` defaults to `2.0`. The returned cleaned `CandidateMap` retains the same grid and includes hallway classifications. `include_details=True` adds routes, classifications, removal reasons, and consolidation attempts.

## Candidate Scoring (`fpg_core.candidate_scoring`)

Scoring evaluates approximate circular room footprints around hints, not solved room geometry. The full preprocessed specification determines their allocated areas, including reserved hallway area. Five evaluators are enabled by default: Zone Suitability, Exterior Clearance, Circulation Quality, Functional Group Purity, and Spatial Occupancy. Spatial Distribution is available but disabled. Occupancy measures overlap and overflow; group purity combines intrusion and compactness; circulation quality combines physical proximity with the supplied routes and hallway traffic. Required transit is resolved during circulation, not by scoring.

```python
def score_one_trial(raw_candidate):
    circulation = refine_candidate_circulation(
        CandidateCirculationRequest(raw_candidate, prepared.generation_spec.room_relations),
        config=circulation_config,
    ).result
    return evaluate_candidate(
        CandidateScoringRequest(
            specification=prepared.generation_spec,
            candidate=circulation.candidate,
            hallway_classifications=circulation.hallway_classifications,
            final_circulation=circulation.final_circulation,
        ),
        registry=candidate_registry,
        config=candidate_scoring_config,
    ).result.total_score
```

The scoring execution exposes `ScoringResult` in `.result`. Without `final_circulation`, circulation quality is inapplicable. After circulation, derive the candidate-specific specification for the solver; do not use it for scoring. Search can record an unusable observation without letting it become the best result, or fail a trial when evaluation raises. See the [scoring reference](../reference/candidate_scoring.md) and [search reference](../reference/candidate_search.md).
