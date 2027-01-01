# Existing V3 evaluation inventory

Baseline: V3 evaluator at commit `74bfa4a`. This document classifies all 57 existing rules for refinement planning. The three-stage classification is proposed, not the current runtime architecture: V3 currently has 30 mandatory rules and 27 quality rules. Dimensions use project units (10 units = 1 metre). Defaults are policy-dependent.

## 1. Foundational validation (9)

These checks establish whether candidate data and geometry are suitable for evaluation. Proposed outcome: invalid data receives no architectural score.

| ID | Rule | Existing behavior |
|---|---|---|
| CT-01 | Candidate contract | Validates candidate structure and typed fields against the accepted contract. |
| IN-01 | Inventory | Matches requested room identities and types; permits configured auxiliary rooms such as hallways. |
| IN-02 | References | Checks room and opening references for existence and integrity. |
| IN-03 | Ensuite ownership | Checks attached bathroom ownership against the request and permitted ownership count. |
| GE-01 | Polygon validity | Requires supported simple, positive-area, hole-free rectilinear room polygons. |
| GE-02 | Containment | Checks room and opening geometry against the buildable boundary. |
| GE-03 | Overlap | Rejects overlapping room interiors. Shared boundaries are permitted. |
| GE-04 | Connectivity | Requires a single occupied component connected through positive-length boundaries, not merely corner contact. |
| GE-05 | Wall ownership | Detects ambiguous wall ownership associated with overlapping room interiors. |

## 2. Critical evaluation (21)

These checks establish architectural acceptability. Proposed behavior: evaluate critical rules after foundational validation; if any critical rule fails, skip functional evaluation and apply a configurable score ceiling. The critical scoring formula and treatment of undetermined results remain to be decided.

### Dimensions

| ID | Rule | Existing behavior |
|---|---|---|
| DM-01 | Room area | Checks requested room size categories against trusted minimum and maximum area bands. |
| DM-02 | Usable dimensions | Requires a contained rectangular primary region satisfying room-type minimum dimensions; does not reject every narrow extension. |
| DM-03 | Garage dimensions | Requires a contained vehicle-sized region (default 24 × 48 units); does not model vehicle manoeuvring. |
| DM-04 | Veranda and hallway | Checks minimum usable veranda region (default 15 × 15 units) and hallway clearance (default 10 units). |

### Footprint and utilization

| ID | Rule | Existing behavior |
|---|---|---|
| FP-01 | Enclosed voids | Rejects enclosed unallocated pockets within the occupied footprint. |
| FP-02 | Inward recess | Measures supported single-mouth pockets using bounding-box subtraction. Checks mouth width (default 10) and overall depth/width (default 1.0). Internal section widths, nesting and branch counts are not enforced; complex pockets can be undetermined or skipped. |
| UT-01 | Occupied area | Checks the optional maximum occupied area supplied by trusted requirements; otherwise not applicable. |

### Exterior exposure

| ID | Rule | Existing behavior |
|---|---|---|
| EX-01 | Minimum exposure | Requires qualifying exterior wall spans for configured room types; defaults include 20 units for bedrooms/kitchens and 10 for bathrooms. |
| EX-02 | Front exposure | Rejects prohibited bathroom/attached-bathroom exposure on the identified front boundary. |

### Openings

| ID | Rule | Existing behavior |
|---|---|---|
| OP-01 | Role/type compatibility | Checks opening kind, role and owner count, including windows for daylight and garage ownership for vehicle access. |
| OP-02 | Placement | Requires straight axis-aligned segments on the appropriate owner, shared or exterior wall. |
| OP-03 | Width and clearance | Checks configured opening width bounds and clearance from wall ends. |
| OP-04 | Overlap and spacing | Checks opening overlap and minimum window spacing, including explicit grouping exceptions. |
| OP-05 | Privacy interfaces | Requires closable doors at private interfaces; restricts ensuite connections to their owners and disallows windows as room connections. |
| OP-06 | Main entrance | Requires exactly one designated main entrance with an eligible public or semi-outdoor owner. |
| OP-07 | Required openings | Checks trusted opening requirements and garage vehicle access. |

### Circulation

All five rules share a clearance-aware portal graph built from validated openings and eroded walkable room regions. The policy exposes pedestrian footprint width (default 6), hallway clearance (10), and private intermediate room types (bedroom, bathroom, attached bathroom). Route families and most source/destination semantics are hardcoded.

| ID | Rule | Existing behavior |
|---|---|---|
| CI-01 | Accessibility | Requires requested rooms, except garage and veranda, to be reachable from the main entrance through usable pedestrian portals. |
| CI-02 | Communal access | Requires living, kitchen, dining and common bathroom access from the entrance without private intermediate rooms. |
| CI-03 | Bathroom access | Requires bedrooms without a navigable owned ensuite to reach a common bathroom; communal rooms must also reach a common bathroom without prohibited private intermediates. A common bathroom is required. |
| CI-04 | Kitchen–dining access | Requires a usable route between kitchen and dining without private intermediate rooms; direct adjacency is not required. |
| CI-05 | Hallway clearance | Checks minimum hallway clearance using shared hallway analysis; overlaps with DM-04. |

## 3. Functional evaluation (27)

These rules measure quality rather than minimum acceptability. Existing quality rules expose enable switches, weights and rule-specific parameters. Category weights below are the default allocation, not the proposed future scoring formula.

### Room shape (12%)

| ID | Rule | Existing behavior |
|---|---|---|
| SH-01 | Proportions | Scores the aspect ratio of the largest qualifying usable core; preferred maximum 2, zero at 4 by default. |
| SH-02 | Appendages | Measures residual wings outside the usable core, penalizing deep narrow extensions using configurable depth/width preferences. |
| SH-03 | Short walls | Measures the share of room perimeter formed by short wall segments (default threshold 10 units). |
| SH-04 | Usable coverage | Scores the share of room area covered by qualifying usable cores; preferred 90%, zero at 55%. |

### Room sizing (13%)

| ID | Rule | Existing behavior |
|---|---|---|
| SI-01 | Preferred area | Scores room areas against optional preferred bands; not applicable when no bands are configured, as in the default policy. |
| SI-02 | Relative sizing | Scores configured area ratios between comparable requested room groups, such as bedroom/kitchen or bathroom/bedroom. |
| SI-03 | Size consistency | Penalizes area spread among same-type rooms sharing a requested size category. |

### Footprint (16%)

| ID | Rule | Existing behavior |
|---|---|---|
| FP-03 | Complexity | Scores excess perimeter turns normalized by footprint size; also records short steps. |
| FP-04 | Perimeter efficiency | Compares occupied perimeter with an equal-area reference rectangle accounting for footprint aspect ratio. |
| FP-05 | Recess efficiency | Scores weighted recess pocket area relative to occupied area; relies on the same limited FP-02 pocket analysis. |

### Utilization (9%)

| ID | Rule | Existing behavior |
|---|---|---|
| UT-02 | Hallway efficiency | Scores hallway-to-living-room area ratio; preferred maximum 0.5, zero at 1.0. No separate hallway is not penalized. |
| UT-03 | Living allocation | Scores living-room share of indoor allocated area; preferred 12–35% by default. |

### Exposure and placement (12%)

| ID | Rule | Existing behavior |
|---|---|---|
| EX-03 | Rear exposure | Scores rear exterior wall exposure for kitchen and configured circulation room types. |
| PL-01 | Front placement | Scores front setbacks of living room, veranda and garage against configured preferences. |
| PL-02 | Rear kitchen | Scores the fraction of kitchen area in the rear half of the occupied extent. |
| PL-03 | Bathroom/dining placement | Combines preferred bathroom setback from front with dining exterior exposure. |

### Openings (12%)

| ID | Rule | Existing behavior |
|---|---|---|
| OP-08 | Window coverage | Scores total window width against room-type preferences; hallway applicability depends on exterior exposure. Not a ventilation or daylight simulation. |
| OP-09 | Wall preservation | Scores opening end clearance and remaining contiguous wall share. |
| OP-10 | Redundancy | Examines interior pedestrian opening connectivity for redundant or ambiguous alternatives; may be blocked when usefulness cannot be established. |
| OP-11 | Passage width | Scores valid passages between communal rooms against preferred widths (default 15 units). |
| OP-12 | Entrance convenience | Scores main entrance approach alignment/setback and optional service entrance route to kitchen using a distance proxy. |

### Circulation (18%)

| ID | Rule | Existing behavior |
|---|---|---|
| CI-06 | Route efficiency | Scores approximate walking distance and detour ratios for configured route families using validated usable portals. |
| CI-07 | Unserved hallway | Estimates hallway area that does not serve routes between distinct functional destinations using a bounded cell-tree and room-graph proxy. |
| CI-08 | Through-traffic | Scores permitted routes using configured intermediate-room penalties; not a full traffic simulation. |

### Spatial relationships (8%)

| ID | Rule | Existing behavior |
|---|---|---|
| RE-01 | Kitchen–dining proximity | Scores spatial distance between kitchen and dining against preferred and zero-score distances. |
| RE-02 | Room grouping | Scores proximity within communal groups and bedroom groups using separate preferences. |
| RE-03 | Garage/veranda relationships | Scores configured spatial distances for veranda–living, garage–living, garage–kitchen and garage–veranda. |

## Refinement notes

- Preserve rule identities during initial reclassification. Review whether inventory compliance, footprint connectivity and opening geometry belong in foundational or critical validation.
- Review duplicated hallway clearance checks (DM-04 and CI-05).
- Restore V2-level inward recess analysis: section widths/depth ratios, nesting, branches and perpendicular arms. V3 exposes a nesting parameter that its current pocket analyzer does not enforce.
- Mandatory circulation is parameter-configurable but not a composable route-rule system.
- Quality rules can overlap critical checks intentionally: minimum acceptability versus preferred quality. Review whether each quality metric genuinely measures useful architectural behavior.
- No claim of V2 parity or runtime test verification is made here.

## Implementation references

Relative to the V3 workspace: `infrastructure/evaluation/engine.py`, `contracts.py`, `policy.py`, `mandatory/`, `spatial_analysis/`, and `evaluators/`. Default policy: `experiments/t_series/t04a/configuration.default.toml`.

Inventory count: 9 foundational + 21 critical + 27 functional = 57.
