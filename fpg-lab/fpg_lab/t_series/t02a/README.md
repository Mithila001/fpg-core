# T02A — MAP-Elites + Sequence Pair

Self-contained Phase 1 research trial. Core preprocessing supplies room IDs,
width/area/axis limits, a rectangular floor, relations, hallway count range and
10-unit hint grid. No Core changes, solver calls, database migrations, or
imports from T01A. Optional discovery registers the trial automatically.

## Run

From fpg-lab with its normal virtual environment active:

    python -m pip install -r fpg_lab/t_series/t02a/requirements.txt
    python -m fpg_lab.t_series.t02a --request seed/floor_plan_template.minimal.json --evaluations 1000 --seconds 60
    python -m pytest fpg_lab/t_series/t02a/tests -q

Restart Lab and open /experiments/t02a. The UI accepts saved request templates
and run-local configuration edits. The default configuration.json is independent
of shared profiles. Runs, including every evaluated genome, rectangle, score,
route and hint map, are recorded in results/<run_id>/ (ignored by Git).

## Design

- Fixed-size genome: two permutations of stable prepared room slots, one legal
  integer dimension-pair index per slot, active hallway count, two normalized
  offsets. Inactive hallway IDs are filtered on decoding. The decoder uses
  longest paths in horizontal and vertical precedence DAGs, same-order means
  left, reversed-order means below. Floor front is y=0.
- Room size limits are enforced by construction (both dimensions at least the
  minimum width, designated width axis/short side bounded, area range). Hallways
  have a fixed 10-unit short side and variable length/orientation. No extra
  solver-only aspect-ratio constraints are assumed in the trial.
- pyribs GridArchive retains one best candidate per cell. Custom discrete
  swap/move/resize/rotate/count/offset mutations preserve valid genomes. Defaults
  are 16 random seeds then elite mutation with 10% fresh exploration.
- Overflow and directional clearance are critical, each weighted equally in
  the first 50 points. Failed candidates remain eligible for cells and parents
  but score strictly below 50. Functional scoring is skipped, not silently
  marked evaluated. Passing candidates get 50 plus normalized functional score.
  Exterior checks reuse T01A front veranda/garage and rear kitchen/hallway rules.
- Functional circulation builds potential shared-wall midpoint portals (8-unit
  minimum), runs Dijkstra on room/entry-portal states, and measures reachability,
  distance/proximity, crossings, traversal suitability and hallway efficiency.
  Private rooms, garage and veranda are endpoints only, except for a paired
  bedroom accessing its attached bathroom. No confirmed doors are implied.
  Hallways remain in the genome and are penalized for weak contribution rather
  than removed. Direct prepared adjacency relationships are separately scored
  as functional, even if marked hard in the production specification.
- Functional zone preference, group purity, compactness, enclosed voids and
  floor coverage use actual rectangles. Group intrusion uses group bounding
  boxes (a first approximation); hallway alternative connectivity uses degree
  as a proxy. These scoring weights and thresholds are initial hypotheses.
- Seven descriptors follow the T01A concepts: relative private/public X/Y,
  active hallway count, garage/veranda X, non-hallway and hallway centroid
  spread. Inapplicable axes collapse; overflow measurements are clamped only
  for archive indexing, raw values retained. Capacity is theoretical.
- After evaluation, extract rectangle centers and snap to unique interior
  nodes of the prepared grid. Resolve collisions in stable room order; record
  original centers, displacement and collision repairs. Provisional hints are
  diagnostic only, not final passing outputs. Snapping does not change scores.
- Budget checks between candidates; update interval controls snapshot frequency.
  UI includes a native zoom/pan heatmap, selectable parallel lines, a Sequence
  Pair inspector with active permutations, rank/size/coordinate table, pairwise
  precedence, limiting decoder predecessors, layout offset and parent changes,
  decoded rectangles and recorded circulation routes, layered snapped hints,
  replay controls, stage timings and search metrics. Session-local browser setup
  values (including edited request/configuration JSON) persist until reset or
  the browser session ends. Existing run records remain inspectable; room-size
  limits are recorded in manifests of new runs.
- Evaluation view selects one of all seven evaluators and displays the recorded
  score, weighted contribution, component values, detailed measurements and
  geometric overlays. Circulation shows each recorded route request, including
  unreachable pairs; the default entrance filter includes every non-hallway
  room. Dashed red links are diagnostic endpoint links, not travel paths.
  No evaluator score is changed by opening the inspector. Older runs retain
  their original scores; per-room/group geometry is reconstructed from saved
  inputs, and legacy relationship details use current Core preprocessing.
- Candidate list filters switch between all retained elites, passing elites,
  and all historically passing evaluations (including replaced candidates).
  Scores determine the ranking, independent of replay order. New manifests
  store passing observations and prepared room relations. Legacy passing
  candidates are indexed from committed observations when a run is opened.
  Best follows the global best; manual navigation pauses that follow mode.

## Limitations

This is not a solver or a claim of architectural feasibility. Compact
longest-path decoding does not explore arbitrary internal slack. Circulation
is based on potential wall contacts rather than actual door locations.
Benchmarking against T01A, scoring calibration and UI visual verification
remain necessary. No existing experiment is required by this package.
