# V3 evaluation architecture

This is the authoritative contract for the V3 evaluator. The implementation is
in `infrastructure/evaluation/`; the canonical typed registry is
`engine.RULE_REGISTRY`. The T-04-A consumer guide documents input and report
formats. The refined evaluator identifies itself as version `3.2`; prior
`3.0` and `3.1` records retain their original provenance and must not be interpreted as
results under the refined policy. Policy fingerprints distinguish configurations.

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
undetermined, or error result prevents an official score. A confirmed failure still rejects the candidate when other evidence is incomplete; only a complete critical evaluation yields a restricted score.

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

Rule IDs are globally unique. Existing IDs remain stable where a responsibility
is retained; category is the independent domain classification. `IN-04` records
the critical maximum ensuite ownership rule. `OP-14` records critical window
spacing, split from foundational opening interval conflict prevention. Legacy
`SH` and `SI` IDs have `DM` category metadata, `UT-01` is `FP`, `UT-02` is
`CI`, `UT-03` is `DM`, and `PL` IDs have `EX` metadata. This preserves traceability without creating
additional categories. The Phase C responsibility migration and disposition
of every baseline rule are recorded below.

Ensuite references and requested ownership associations are foundational data
integrity. The configured maximum number owned by one bedroom is an
architectural policy check in `IN-04`, while trusted requested ownership is validated against the same per-bedroom limit, so a valid candidate can receive a
critical failure for exceeding it.

The canonical catalog is `rule_registry.RULE_REGISTRY`. Each entry declares a
globally unique ID, descriptive name/responsibility, stage, category, applicable
condition, required shared measurement family, configuration paths, result
behavior, scoring behavior, prerequisites and implementation owner. This keeps
per-rule metadata in one structured source; stage semantics are summarized here
and the old-to-new responsibility destinations are listed in the migration
table. Applicability scope is explicit: universal invariants,
the full plan, declared room targets, declared opening targets, or declared
relationships. A valid rule with no eligible target reports `not_applicable`;
missing required targets are a failure or an inconclusive result according to
the rule. Analysis inputs used to find routes or geometry do not thereby become
independent rule targets. Foundational invariants cannot be disabled by policy.
Trusted policy explicitly configures room-usability and exposure applicability,
main-entrance owners, functional targets, and typed route relationships. Opening
role policies and some functional relationship families remain rule-specific;
the configuration is a focused architectural policy model rather than a generic
rule-expression language.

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

SH-03 is diagnostic and policy validation requires zero scoring weight; disabling it skips that diagnostic. Existing policy profiles must add `rules.inward_recess.max_branches` (the default is 1). Optional `rules.exterior_exposure.minimum_by_room_type` entries add or override minimum spans for supported room types.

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
available to distinguish narrow appendages from broader secondary regions. The
critical room-usability policy defaults to 0.55 qualifying-area coverage and a
3.0 residual depth-to-connection-width limit for bedrooms, bathrooms, attached
bathrooms, living rooms, kitchens and dining rooms. These are provisional
project thresholds, not building regulations. Narrow residuals are critical
only when a rectangular residual has a single straight measurable connection to the largest
qualifying core and is narrower than the required usable width; uncertain
components remain functional or diagnostic evidence. Garage and veranda keep
their asymmetric critical rectangle requirements. Hallways are excluded from
room-shape thresholds.
Configured garage width/length and veranda breadth/depth remain independent;
each check permits the configured rectangle to rotate where policy allows.

Footprint measurements derive from the occupied union of validated rooms and
keep room boundaries, shared boundaries and occupied boundaries distinct.
Exposure measurements use each room's actual exterior boundary, continuous
directional wall spans, footprint-relative setbacks, rear-area share and the trusted
buildable-boundary front reference. Exposure does not establish daylight or
ventilation performance.

Opening analysis records interval length and orientation, owner-specific wall
runs, actual endpoint clearances, remaining wall segments, overlap and window
spacing. A room connection is a pedestrian portal only when the opening passes
validation and the modeled pedestrian footprint can traverse it.

Circulation uses clearance-eroded walkable regions joined by validated
traversable portals. Room identity remains separate from those regions. Route
origins and destinations are representative points in their selected clearance
regions; entrance routes start from the usable side of the validated portal. Intermediate
travel uses a visibility-graph shortest path within each region and searches
portal alternatives without routing through intermediate room representatives. Up to three distinct portal routes are reported.

Typed trusted-policy route requirements define CI-01 through CI-04 and CI-09.
They retain required-room selection, privacy restrictions, owned and navigable
ensuite exemptions, missing-target behavior, target cardinality and optional
critical maximum distances. CI-09 uses the same navigable route facts as
CI-06/CI-08, with its distance search deferred until functional evaluation, and has a 50-unit preferred distance and 100-unit zero-score
distance; there is no default hard maximum. Kitchen/dining CI-04 also shares its
configured room relationship and preferred detour with CI-06. The
`shortest_path_in_modeled_clearance_graph` assurance label applies only to this
modeled graph. In-region visibility searches are bounded to 128 polygon
vertices and do not measure regions with holes; if connectivity is proven but
distance cannot be measured, the result is inconclusive. Route evidence
includes traversed room and opening IDs plus a point witness through the
selected portals.

Inward recess analysis uses the recovered section sweep, including branches
and perpendicular arms. FP-02 applies configured mouth, section depth-ratio
nesting and branch-count limits; FP-05 consumes the same measurements. Complex unsupported
geometry is not repaired during analysis.

## Scoring

Foundational validation has no numerical architectural score. Critical
satisfaction is the configured-weight fraction of applicable critical
requirements that conclusively pass. It is not reported as definitive when any
applicable critical result is inconclusive. The trusted TOML policy sets
`[evaluation].critical_score_ceiling`, initially 50, strictly between 0 and
100.

When critical requirements finish with complete evidence and at least one failure:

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
stage, category, applicability, shared measurement family, architectural
condition, configuration paths, result/scoring behavior, prerequisites and
evaluator ownership. `MANDATORY` and `QUALITY_IDS` are ordered execution
projections. Development verification checks registry uniqueness and metadata
consistency. Evaluators remain ordinary typed Python functions; the registry is
not an executable rule language.

TOML policy schema version 3 is trusted configuration. Versions 1 and 2 are
rejected with a migration message. Migrate older profiles by replacing the
eight legacy category weights with DM/FP/EX/OP/CI/RE weights, adding
`[rules.room_usability]`, setting `openings.main_entrance.eligible_room_types`,
adding `rules.circulation.route_requirements`, and disabling OP-10 and RE-01.
Unsupported old configurations are rejected rather than reinterpreted. The
critical ceiling and one strictly
positive weight per registered critical rule are configured under
`[evaluation]`. Functional category weights use DM 29, FP 16, EX 12, OP 12,
CI 23, and RE 8; local rule weights are normalized within each category.
`[rules.room_usability]` explicitly declares applicable room types and the
provisional 0.55 coverage and 3.0 residual-ratio limits. OP-10 must be disabled
and receives no active scoring weight. SH-03 remains measured as supporting
evidence with zero scoring weight. UT-02 measures hallway area against the
configured total of relevant indoor room types; its preferred and zero-score
thresholds retain the former numeric baseline. Unknown or contradictory fields
fail policy loading. Ordinary room types require a minimum usable width;
garages require width and length, and verandas require breadth and depth.
Hallway clearance is configured in `rules.circulation`, not `room_sizes`.
Missing dimensions never select hardcoded defaults. Nested route and opening
preferences and relationship room types are validated when policy is loaded.
Remove obsolete `scoring.rules."FP-03".reference_span` and `room_sizes.hallway`
fields from older profiles; neither affected evaluation.
Foundational checks have no policy enable switch. Do not introduce a new rule
without a unique ID, explicit stage/category/applicability/owner, matching
execution projection, focused evidence test and this specification's updates.
When moving or splitting responsibilities, preserve the prior ID or record a
clear trace in this document and rule metadata. Keep default architectural
guarantees represented.

## Current consolidation boundary

Phase A established the stages and shared category vocabulary. Phase B shares
room, footprint, exposure, opening and clearance-aware navigation measurements
across evaluators. Phase C consolidates category responsibilities, adds
critical room-usability coverage and narrow-residual checks, changes hallway
efficiency to a configured indoor-area denominator, adds typed route policy,
splits entrance positioning from service-route convenience, updates category
weights, and removes OP-10 and RE-01 from active scoring. The table below
records the implemented migration contract for all 57 baseline rules.

## Phase C responsibility contract

Stage remains independent of category. The nine categories are CT (contract),
IN (inventory and associations), GE (geometric integrity), DM (room dimensions
and usability), FP (footprint and utilization), EX (exposure and placement), OP
(openings), CI (circulation), and RE (spatial relationships). Baseline IDs
remain stable where useful; a legacy prefix does not override the registry's
category.

Foundational validation is fixed and policy-independent: candidate contract;
requested room identity and inventory; references and associations; supported
polygon representation; nonconflicting spatial occupancy; opening geometry,
ownership, and interval-conflict integrity. Architectural policy is applied
only after these prerequisites pass. Buildable containment and single
connected occupied footprint are critical FP responsibilities, not
foundational validity.

Critical and functional rules consume shared analysis records. Room shape and
usable-region measurements, and footprint recess measurements, are not
recalculated by separate scoring logic. Opening roles, widths, endpoint
clearances, and remaining wall segments share opening analysis. Circulation
requirements consume clearance-aware navigation results. Every result retains
applicable target evidence. Critical requirements evaluate every required
target and fail on any confirmed violating target; averages cannot hide a
critical failure. Functional aggregation remains centrally weighted and keeps
individual measurements. Aggregation is selected per responsibility rather
than forcing worst-target behavior on every functional metric.

### Provisional room-usability policy

For explicitly configured room types only, DM may enforce critical minimum
usable-area coverage of 0.55 and a maximum depth-to-width ratio of 3.0 for a
reliably identified narrow residual extension. These are provisional,
project-specific thresholds, not building regulations. They do not apply to
hallways. The complete room shape must be considered so a small qualifying
rectangle cannot mask severe impracticality. If analysis cannot distinguish a
harmful narrow extension from useful secondary geometry, it supplies functional
or diagnostic evidence instead of a critical violation. No additional critical
shape cutoff is implied. Garage and veranda minimum-region dimensions use the
same mechanism as other rooms, with explicit asymmetric dimensions; hallway
clearance remains a separate CI responsibility.

### Footprint, exposure, and openings

FP owns containment, connectivity, enclosed unallocated voids, recess
acceptability, and trusted maximum occupied area. No minimum utilization target
or courtyard exception is implied. Recess findings preserve section-level
mouth/internal widths, depth ratios, nesting, branches, and perpendicular
sections. Functional footprint turns, perimeter efficiency, and recess quality
remain distinct measurements when they describe distinct properties.

EX minimum exposure uses the longest continuous qualifying exterior span, and
distinguishes front exposure,
footprint-relative placement, and site-facing orientation. Rear placement and
rear-facing exterior exposure are separate. Bathroom setback and dining
exposure are separate requirements. Placement does not prove road access.
Opening functional width is a proxy for potential daylight/ventilation
suitability, not a simulation. Preferred passage width applies to configured
passage relationships, not required closable private doors. OP-10 redundant
opening quality is removed from active functional scoring; useful connectivity
diagnostics may remain without a synthetic perfect score. OP-12 entrance
positioning is an OP/EX placement responsibility; a service-entry-to-kitchen
convenience objective is a CI route.

### Circulation and spatial relationships

CI owns hallway clearance once, route reachability and quality, route-based
intermediate-room traversal, service-entry route convenience, and circulation
space efficiency. Route definitions are typed architectural relationships,
not a general expression language. A definition identifies source and
destination selection, target cardinality, applicability, reachability,
permitted/prohibited intermediate types, endpoint exceptions, conditional
exemptions, optional maximum/preferred distances, detour preferences,
intermediate penalties, and aggregation. Existing main-entry access, privacy
compliance, eligible bathroom access, owned-ensuite exemption, common-bathroom
availability, and kitchen/dining access semantics remain required. An ensuite
exemption requires the owned relationship and navigable access to be
established. Missing required targets are failures or inconclusive results,
never not-applicable. Route measurements characterize paths in the modeled
clearance graph; they are not traffic congestion simulation.

Hallway area efficiency uses hallway area relative to explicitly defined
relevant indoor allocated area, alongside unserved hallway area and branch
analysis. It does not use living-room area as its principal denominator, does
not reward an oversized living room, and does not penalize a missing hallway
when circulation quality is otherwise satisfied. RE retains geometric
relationships where spatial arrangement itself matters (such as grouping or
configured garage/veranda relations). Access convenience is evaluated in CI;
pairwise proximity does not establish comprehensive functional zoning.

### Functional score policy

The starting consolidated category allocation is DM 29, FP 16, EX 12, OP 12,
CI 23, and RE 8. These are provisional project-specific weights, derived from
the previous allocation and reassignment of utilization responsibilities, not
empirically optimized values. Per-rule weights are normalized within category;
only enabled, applicable requirements contribute. Explicitly disabled and
genuinely non-applicable rules are excluded; unknown applicable evidence makes
coverage incomplete. The raw functional score remains independent from the
combined final score. A critical failure gates functional evaluation and
cannot be compensated by functional quality. No active functional rules means
no functional score. Preferred absolute-area bands stay opt-in without a
configured preference.

## Baseline rule migration (57 rules)

Disposition terms: **retained** keeps the responsibility and ID;
**reclassified** keeps its responsibility/ID but moves its category or stage;
**merged** moves responsibility into a shared mechanism while retaining useful
individual findings; **split** separates mixed integrity/policy or distinct
architectural concerns; **removed from active scoring** no longer contributes
a score; **supporting analysis/diagnostic** retains evidence without an
independent active score. A row can use multiple terms when the baseline rule
mixed concerns.

| Old ID | Baseline responsibility | Phase C disposition / destination |
| --- | --- | --- |
| CT-01 | Candidate contract | Retained as foundational CT-01. |
| IN-01 | Requested room inventory | Retained as foundational IN-01. |
| IN-02 | Reference integrity | Retained and extended for foundational reference/association integrity (IN-02). |
| IN-03 | Ensuite ownership integrity and count | Split: structural ownership/reference integrity remains foundational under IN-02/IN-03; maximum ownership is critical IN-04. |
| GE-01 | Room polygon validity | Retained as foundational GE-01. |
| GE-02 | Buildable containment | Reclassified from foundational to critical FP containment; legacy ID remains globally unique and reports category FP. |
| GE-03 | Room overlap prevention | Retained as foundational GE spatial occupancy integrity. |
| GE-04 | Footprint connectivity | Reclassified from foundational to critical FP connectivity; legacy ID remains globally unique and reports category FP. |
| GE-05 | Shared-wall ownership diagnostic | Merged into GE-03 spatial occupancy integrity; retain overlap/wall-ownership evidence as supporting diagnostic. |
| DM-01 | Required room area bounds | Retained as critical DM-01. |
| DM-02 | General usable rectangle | Retained and strengthened as the common critical DM usable-region mechanism. |
| DM-03 | Garage usable region | Merged into DM-02 using explicit garage width/length parameters. |
| DM-04 | Veranda usable region and hallway clearance | Split: veranda region merges into DM-02; hallway clearance belongs to one CI responsibility (CI-05). |
| FP-01 | Enclosed unallocated voids | Retained as critical FP void prohibition; no courtyard exception. |
| FP-02 | Inward recess limits | Retained and strengthened using recovered section-level shared recess analysis. |
| UT-01 | Optional maximum occupied area | Reclassified to critical FP; preserve only the trusted explicit maximum and do not add a minimum utilization rule. |
| EX-01 | Minimum exterior exposure | Retained as critical EX with explicit room-type applicability and continuous-span measurements. |
| EX-02 | Prohibited front exposure | Retained as critical EX with explicit applicability. |
| OP-01 | Role/type/owner compatibility | Split: foundational role/kind/ownership integrity remains OP-01; architectural role/type compatibility is critical OP policy. |
| OP-02 | Opening placement and wall association | Reclassified to foundational OP opening geometry/ownership integrity. |
| OP-03 | Width and wall-end clearance | Retained as critical OP using shared opening geometry; preferred clearance uses the same evidence. |
| OP-04 | Overlap and spacing | Split: conflicting intervals remain foundational OP integrity; architectural window spacing is critical OP-14. |
| OP-05 | Privacy and ensuite interfaces | Split: valid connection semantics remain foundational; privacy/closability and owned-ensuite restrictions remain critical OP. |
| OP-06 | Main entrance | Split: designation integrity is foundational; exact required count and eligible owner types are critical OP. |
| OP-07 | Required openings and garage access | Retained as critical OP required provision, including required garage vehicle access. |
| OP-08 | Window-width adequacy | Retained as functional OP proxy for potential daylight/ventilation suitability, not a physical simulation. |
| OP-09 | End clearance and remaining wall | Retained as functional OP using shared opening measurements; avoid duplicate substantial penalty with OP-03. |
| OP-10 | Redundant opening quality | Removed from active functional scoring; preserve useful connectivity diagnostics as supporting analysis only. |
| OP-11 | Passage width quality | Retained as functional OP, explicitly scoped to intended passage relationships. |
| OP-12 | Entrance positioning and service route | Split: OP-12 evaluates entrance positioning; service-entry-to-kitchen route convenience is CI-09 and consumes navigable route measurements. |
| CI-01 | Main entrance access to required rooms | Retained as critical CI route requirement with explicit target semantics. |
| CI-02 | Privacy-compliant communal access | Retained as critical CI route requirement with private intermediate restrictions. |
| CI-03 | Eligible bathroom access | Retained as critical CI, preserving owned-ensuite exemption, required common bathroom, and communal bathroom access. |
| CI-04 | Kitchen/dining access | Retained as critical CI reachability; no assumed adjacency or hard distance. |
| CI-05 | Hallway clearance | Retained as the single authoritative critical CI hallway-clearance responsibility; merged with the hallway portion of DM-04. |
| CI-06 | Route efficiency | Merged with configurable CI route definitions; use modeled navigable distance and detour evidence. |
| CI-07 | Unserved hallway area | Retained as functional CI evidence and combined with circulation-space efficiency; do not automatically label all off-route area waste. |
| CI-08 | Through-traffic | Merged into functional CI route quality as intermediate-room traversal penalty; remains a route proxy, not congestion simulation. |
| SH-01 | Usable-core proportions | Reclassified to DM; share qualifying-region analysis and contribute to room proportion quality. |
| SH-02 | Residual appendages | Reclassified to DM; retain functional handling and use critical handling only for reliably identified severe narrow residuals. |
| SH-03 | Short wall share | Reclassified to DM supporting evidence; not an independent substantial penalty by default. |
| SH-04 | Usable-area coverage | Reclassified to DM; shared analysis supports preferred coverage and provisional critical floor for explicitly applicable types. |
| SI-01 | Preferred absolute room area | Reclassified to DM; retained as opt-in preferred-band scoring. |
| SI-02 | Relative room size ratios | Reclassified to DM room sizing/allocation; retain configured relationship measurements. |
| SI-03 | Comparable-room consistency | Reclassified to DM room sizing/allocation; retain individual group evidence and suitable functional aggregation. |
| UT-02 | Hallway/living area ratio | Reclassified to CI and replaced as the principal metric by hallway area versus defined relevant indoor allocated area, with unserved/branch evidence. |
| UT-03 | Living-room area allocation | Reclassified to DM and merged into room area allocation/balance; no duplicate standalone category weight. |
| FP-03 | Footprint turn complexity | Retained as functional FP complexity, using shared footprint geometry. |
| FP-04 | Perimeter efficiency | Retained as functional FP compactness; distinct from turn complexity. |
| FP-05 | Recess quality | Retained as functional FP using the same full recess analysis as critical FP-02; avoid duplicate penalties for already-illegal sections. |
| EX-03 | Rear exterior exposure | Retained as functional EX exposure, distinct from rear placement and scoped to configured types. |
| PL-01 | Front placement | Reclassified to functional EX; retain preferred positioning without inventing default critical limits. |
| PL-02 | Rear kitchen placement | Reclassified to functional EX; preserve footprint-relative rear-area semantics, distinct from directional exposure. |
| PL-03 | Bathroom setback and dining exposure | Split into functional EX-04 bathroom setback and EX-05 dining exposure using shared exposure analysis. |
| RE-01 | Kitchen/dining proximity | Reclassified to CI as supporting diagnostics and disabled from active scoring; CI-04/CI-06 own the navigable access guarantee and convenience score. |
| RE-02 | Communal and bedroom grouping | Retained as functional RE geometric grouping where proximity itself matters. |
| RE-03 | Garage/veranda relationships | Retained as functional RE configured spatial relationships; coordinate with EX placement and CI pedestrian access. |

The table accounts for every baseline ID exactly once. It is the migration
contract: split responsibilities have distinct runtime results where needed,
merged responsibilities share one evaluator mechanism, and category metadata
is authoritative even when a stable legacy ID has another prefix. Foundational
invariants cannot be disabled by architectural policy.

## Configuration and migration

The Phase C trusted TOML contract keeps policy separate from candidate input.
Configuration must reject
unknown rule IDs, categories, fields, domain values, unsupported applicability,
missing required fields, non-finite or out-of-range numbers, unordered
preferred/zero thresholds, contradictory route requirements, and legacy schema
versions. Old policy files require an explicit migration or an actionable
unsupported-version error; they are never silently reinterpreted. Every
accepted parameter must be consumed by an active evaluator. Applicable room
and opening types, relationships, thresholds, critical weights, functional
weights, penalties, exemptions, and aggregation policies are explicit.
Foundational invariants have no architectural enable switch. A requirement in
this contract is not evidence that runtime supports it until validation and
evaluation consume its setting.

Route definitions are typed policy data, validated against supported room types,
roles, cardinalities, restrictions, exemptions, threshold ordering and rule IDs.
Main-entrance-dependent rules require exactly one established designated
entrance of an eligible owner type; no arbitrary entrance selection is
allowed. Eligible owner types come from trusted main-entrance policy. Explicit
missing destinations remain critical failures or blocked outcomes according to
the route requirement; they are not silently treated as inapplicable.

Functional weights use the consolidated provisional category distribution DM 29,
FP 16, EX 12, OP 12, CI 23 and RE 8. The previous category allocation is the
baseline; the redistributed weights reflect reassigned utilization and route
responsibilities and are project policy values, not optimized measurements.
Within-category weights remain policy-controlled. OP-10 and RE-01 are disabled
with zero weight, so neither affects score or score coverage. SH-03 remains
available as short-wall evidence with zero default weight. Critical and
functional scores remain independent; functional quality cannot compensate for
a critical failure.

Current rule IDs retain global uniqueness and descriptive registry names; the
category is carried independently in registry metadata. EX-04 and EX-05 are
separate bathroom-setback and dining-exposure results, while EX-06 owns service
entrance rear positioning and CI-09 owns service-route convenience.

Out of scope for this phase: natural-ventilation or daylight simulation,
vehicle turning/maneuverability simulation, traffic congestion simulation, and
general-purpose functional-zoning inference. Do not describe 2D proxies as
guarantees of those real-world properties.


The default recess policy separately limits section nesting and branch count to one, matching the two V2 checks; recovered detection alone does not establish parity for every geometry. Incomplete recess analysis retains independently confirmed findings. Hallway efficiency uses the indoor allocated area denominator, with provisional full-score and zero-score thresholds of 0.15 and 0.40 respectively. These are configurable working defaults, not validated architectural standards.
