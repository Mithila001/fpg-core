# T02A — MAP-Elites + Sequence Pair

Uses the official `fpg-core` checkout.

Self-contained Phase 1 research trial. Core preprocessing supplies room IDs,
width/area/axis limits, a rectangular floor, relations, hallway count range and
10-unit hint grid. No Core changes, solver calls, database migrations, or
imports from T01A. Optional discovery registers the trial automatically.

## Run

From fpg-lab with its normal virtual environment active:

    python -m pip install -e ".[trials]"
    python -m fpg_lab.experiments.t_series.t02a --request src/fpg_lab/foundation/defaults/floor_plan_template.minimal.json --evaluations 1000 --seconds 60
    python -m pytest src/fpg_lab/experiments/t_series/t02a/tests -q

Restart Lab and open /experiments/t02a. The UI accepts saved request templates
and run-local configuration edits. The default configuration.json is independent
of shared profiles. Every evaluated genome, rectangle, score, route and hint map
is retained in both storage modes. The **Save results** switch (on by default)
controls whether results are kept on disk.

- Saved runs use `data/t02a/<run_id>/manifest.json` and `observations.bin` (ignored
  by Git). Each observation is losslessly compressed with zlib and has its own
  length-prefixed frame; byte offsets in the manifest allow direct replay and
  inspection without decompressing the entire run. CLI runs are saved.
- With saving off, the same compressed observations and manifest stay in server
  memory, survive browser refresh, and disappear when another T02A run starts
  or Lab restarts. Only one temporary run is retained. Its compressed
  observations are capped at 128 MiB; reaching the cap stops the run with an
  error while preserving the observations already committed.
- Stop any active run before deleting its entire result folder. No database
  changes are needed. Result format version 2 replaces the old JSONL format;
  delete old run directories rather than migrating them.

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
- **Configure seeding** edits a separate trial-local `seeding` section (not
  evaluation `zones`). The default 80% guided / 20% unrestricted mix applies
  to both initial and subsequent fresh seeds, not to elite mutations. The
  editor selects a room type, toggles preferred cells in a back-to-front grid,
  and applies the draft to the run-local configuration JSON. Empty cells for
  a room type mean no preference. Guided seeding samples centers within the
  selected zones, projects them into the two permutations using x+y and x-y,
  and fits the decoded layout's global translation to the targets. The decoder
  still determines actual room positions; preferred zones are not hard
  constraints. Setting the guided percentage to zero preserves the original
  random initializer and RNG sequence. The manifest records the effective
  seeding settings and guided count; replay identifies guided seeds as
  `guided_random`. No shared profiles or database changes are involved.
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
  values (including edited request/configuration JSON and the save switch)
  persist until reset or the browser session ends. Room-size limits are recorded
  in the run manifest.
- Evaluation view selects one of all seven evaluators and displays the recorded
  score, weighted contribution, component values, detailed measurements and
  geometric overlays. Circulation shows each recorded route request, including
  unreachable pairs; the default entrance filter includes every non-hallway
  room. Dashed red links are diagnostic endpoint links, not travel paths.
  No evaluator score is changed by opening the inspector. Original scores are
  retained; per-room/group geometry is reconstructed from recorded inputs.
- Candidate list filters switch between all retained elites, passing elites,
  and all historically passing evaluations (including replaced candidates).
  Scores determine the ranking, independent of replay order. Manifests store
  passing observation indexes and prepared room relations.
  Best follows the global best; manual navigation pauses that follow mode.

## Limitations

This is not a solver or a claim of architectural feasibility. Compact
longest-path decoding does not explore arbitrary internal slack. Circulation
is based on potential wall contacts rather than actual door locations.
Benchmarking against T01A, scoring calibration and UI visual verification
remain necessary. No existing experiment is required by this package.
