# V3 evaluation architecture

This is the authoritative contract for the V3 evaluator. The implementation is
in `infrastructure/evaluation/`; the canonical typed registry is
`engine.RULE_REGISTRY`. The T-04-A consumer guide documents input and report
formats.

## Stages and progression

Evaluation runs in order: foundational validation, critical evaluation, then
functional evaluation. Candidate parsing and typed contract validation can
return structured input errors before the engine is called.

Foundational validation checks candidate shape and identity, reference and
association integrity, supported room polygons, nonconflicting occupancy, and
opening role/geometry/wall integrity. It has no architectural score. A fail,
blocked, undetermined, or error result stops progression; later rules are
reported as `skipped` with the stage gate reason.

Critical evaluation checks architectural acceptability, including buildable
containment, connected footprint, room dimensions, ensuite ownership limits,
opening policy, required entrance and opening provision, exposure, footprint,
and circulation. Independent critical checks continue after a confirmed
failure. Any critical fail prevents functional execution. A blocked,
undetermined, or error result also prevents acceptance and an official score.

Functional evaluation runs only after every applicable critical requirement is
proven. Its existing 0–100 quality score remains available as the raw
functional score. If functional coverage is incomplete, measurements and
coverage remain visible while the official functional and final scores are
unavailable.

## Categories and identifiers

Stage and category are separate registry fields. Shared category vocabulary:

| Prefix | Category |
| --- | --- |
| CT | Contract |
| IN | Inventory and associations |
| GE | Geometric integrity |
| DM | Room dimensions and usability |
| FP | Footprint and utilization |
| EX | Exposure and placement |
| OP | Openings |
| CI | Circulation |
| RE | Spatial relationships |

Rule IDs are globally unique. Existing IDs remain for traceability while
responsibilities are refined. `IN-04` records the critical maximum ensuite
ownership rule. `OP-14` records critical window spacing, split from foundational
opening interval conflict prevention. Functional `SH` and `SI` map to `DM`,
`UT` to `FP`, and `PL` to `EX` in registry category metadata; final identifier
migration and broader architectural consolidation are Phase C work.

Ensuite references and requested ownership associations are foundational data
integrity. The configured maximum number owned by one bedroom is an
architectural policy check in `IN-04`, so a valid candidate can receive a
critical failure for exceeding it.

Each registry entry declares a name, stage, category, applicability scope,
supported configuration parameter paths, prerequisites and implementation
owner. Applicability scope is explicit: universal invariants,
the full plan, declared room targets, declared opening targets, or declared
relationships. A valid rule with no eligible target reports `not_applicable`;
missing required targets are a failure or an inconclusive result according to
the rule. Analysis inputs used to find routes or geometry do not thereby become
independent rule targets. Foundational invariants cannot be disabled by policy.
Rule-specific applicability configuration refinement is reserved for Phase C.

## Result semantics

`EvaluationResult` schema version 2 exposes independent `foundational`,
`critical`, and `functional` stage results, per-rule stage/category metadata,
execution reasons, score coverage, and provenance. Results and nested evidence
remain immutable.

| Status | Meaning |
| --- | --- |
| `pass` / `fail` | Applicable requirement conclusively satisfied / violated |
| `measured` | Functional measurement with a valid raw score |
| `not_applicable` | Valid rule has no eligible target |
| `disabled` | Explicit trusted policy exclusion |
| `blocked` | Required analysis or prerequisite unavailable |
| `undetermined` | Analysis cannot conclude |
| `error` | Evaluator or result contract failed |
| `skipped` | Stage gate intentionally prevented execution |

Only `pass` is accepted as a successful applicable mandatory result. Unknown
mandatory outcomes are never counted as pass. Circulation requirements that
depend on the main entrance are blocked if its designation is absent or
ambiguous; the evaluator does not select one arbitrarily.

## Shared completed-plan analysis

Shared analysis measures the validated completed candidate; it does not alter
candidate geometry or assign architectural scoring weights. Room geometry
records area, perimeter, bounds and normalized wall runs. Qualifying contained
rectangles are enumerated lazily and reused by DM-02 through DM-04 and SH-01,
SH-02 and SH-04 when dimensions match. The bounded enumeration budget is
150,000 candidate rectangles across requested orientations. Exceeding the
budget produces blocked/inconclusive results, never zero usable area. Usable
coverage is the union of qualifying rectangles; residual geometry remains
available to distinguish narrow appendages from broader secondary regions.
Configured garage width/length and veranda breadth/depth remain independent;
each check permits the configured rectangle to rotate where policy allows.

Footprint measurements derive from the occupied union of validated rooms and
keep room boundaries, shared boundaries and occupied boundaries distinct.
Exposure measurements use each room's actual exterior boundary, directional
wall spans, footprint-relative setbacks, rear-area share and the trusted
buildable-boundary front reference. Exposure does not establish daylight or
ventilation performance.

Opening analysis records interval length and orientation, owner-specific wall
runs, actual endpoint clearances, remaining wall segments, overlap and window
spacing. A room connection is a pedestrian portal only when the opening passes
validation and the modeled pedestrian footprint can traverse it.

Circulation uses clearance-eroded walkable regions joined by validated
traversable portals. Room identity remains separate from those regions. Route
origins and destinations are representative points in their selected clearance
regions (secondary service entries use the entry portal as their origin); intermediate
travel uses a visibility-graph shortest path within each region and searches
portal alternatives without routing through intermediate room representatives. Up to three distinct portal routes are reported. The
assurance label `shortest_path_in_modeled_clearance_graph` applies only to this
modeled graph. In-region visibility searches are bounded to 128 polygon
vertices and do not measure regions with holes; if connectivity is proven but
distance cannot be measured, the result is inconclusive. Route evidence
includes traversed room and opening IDs plus a point witness through the
selected portals.

Inward recess analysis uses the recovered section sweep, including branches
and perpendicular arms. FP-02 applies configured mouth, section depth-ratio
and nesting limits; FP-05 consumes the same measurements. Complex unsupported
geometry is not repaired during analysis.

## Scoring

Foundational validation has no numerical architectural score. Critical
satisfaction is the equal-weight fraction of enabled, applicable critical
requirements that conclusively pass. It is not reported as definitive when any
applicable critical result is inconclusive. The trusted TOML policy sets
`[evaluation].critical_score_ceiling`, initially 50, strictly between 0 and
100.

When critical requirements conclusively finish with at least one failure:

```text
final_score = critical_score_ceiling * critical_satisfaction
```

When every applicable critical requirement passes and functional scoring is
complete:

```text
final_score = critical_score_ceiling
              + (100 - critical_score_ceiling) * raw_functional_score / 100
```

The legacy `quality_score` remains the raw functional score and is unavailable
when critical evaluation fails or is inconclusive. `critical_satisfaction`,
`critical_score_ceiling`, `raw_functional_score`, `final_score`, and
`acceptance_status` are separate result fields. No active functional scoring
rules means no functional score, not a synthetic 100.

## Registry, policy and change process

The typed registry in `infrastructure/evaluation/rule_registry.py` is the canonical source for rule
stage, category, applicability scope and evaluator ownership. `MANDATORY` and
`QUALITY_IDS` are ordered execution projections. Development verification
checks registry uniqueness and metadata consistency. Evaluators remain ordinary
typed Python functions; the registry is not an executable rule language.

TOML policy schema version 2 is trusted configuration. Version 2 adds the
required critical ceiling and weight table; older version-1 profiles must be
migrated by adding `[evaluation]` and one positive `[evaluation.critical_weights]`
entry per registered critical rule. Unknown or contradictory fields fail policy loading.
The critical ceiling and a strictly positive weight for every registered
critical rule are configured under `[evaluation]`; weights default to 1 in the
bundled profile. Existing critical
thresholds and functional scoring switches remain in their current sections.
Foundational checks have no policy enable switch. Do not introduce a new rule
without a unique ID, explicit stage/category/applicability/owner, matching
execution projection, focused evidence test and this specification's updates.
When moving or splitting responsibilities, preserve the prior ID or record a
clear trace in this document and rule metadata. Keep default architectural
guarantees represented.

## Current consolidation boundary

Phase A established the stages and shared category vocabulary. Phase B shares
room, footprint, exposure, opening and clearance-aware navigation measurements
across the existing evaluators while retaining their identifiers and policy
thresholds. Broad rule consolidation, configurable route-rule composition,
final identifier migration and new architectural thresholds remain Phase C
work. The score ceiling and stage gates remain active runtime behavior.
