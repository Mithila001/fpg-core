# FPG Core feature reference

These files are the consumer-facing documentation for individual `fpg-core` features. Read [`../API_GUIDE.md`](../API_GUIDE.md) for package-wide units, execution envelopes, versioning, and integration behavior. [Shared contracts](shared_contracts.md) covers domain types and exports.

| Feature | Document |
|---|---|
| Buildable Land | [buildable_land.md](buildable_land.md) |
| Usable Land | [usable_land.md](usable_land.md) |
| Floor Plan Preprocessing | [floor_plan_preprocessing.md](floor_plan_preprocessing.md) |
| Candidate Search | [candidate_search.md](candidate_search.md) |
| Candidate Circulation | [candidate_circulation.md](candidate_circulation.md) |
| Candidate Scoring | [candidate_scoring.md](candidate_scoring.md) |
| Floor Plan Solver | [floor_plan_solver.md](floor_plan_solver.md) |
| Floor Plan Post-Processing | [floor_plan_post_processing.md](floor_plan_post_processing.md) |
| Floor Plan Openings | [floor_plan_openings.md](floor_plan_openings.md) |
| Floor Plan Ventilation | [floor_plan_ventilation.md](floor_plan_ventilation.md) |
| Floor Plan Quantities | [floor_plan_quantities.md](floor_plan_quantities.md) |
| Geometry Analysis | [geometry_analysis.md](geometry_analysis.md) |
| Requirement documents | [requirements.md](requirements.md) |
| Floor Plan Scoring | [floor_plan_scoring.md](floor_plan_scoring.md) |

The generated [configuration field catalog](configuration.md) indexes dataclass
types, constructor defaults and required fields; its feature links lead to the
authoritative purpose, units, effective defaults, and validation rules.

Internal architecture and feature notes are linked from the [documentation map](../README.md); they explain implementation rationale separately from these consumer contracts.
