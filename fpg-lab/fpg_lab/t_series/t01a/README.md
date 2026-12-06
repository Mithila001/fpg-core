# T01A - Quality-Diversity Candidate Search

T01A is a removable research trial for MAP-Elites hint map search with Gaussian
mutation. It uses Core preprocessing, circulation refinement and candidate
scoring, but does not run an alternative search engine or the floor-plan solver.
It is not yet a replacement for Core candidate search.

## Install and run

From `fpg-lab/` with the Lab virtual environment active:

```powershell
python -m pip install -r fpg_lab/t_series/t01a/requirements.txt
python -m fpg_lab.t_series.t01a --help
python -m fpg_lab.t_series.t01a --request seed/floor_plan_template.minimal.json --profile seed/system_configuration.default.json --evaluations 32 --seconds 60
python -m pytest fpg_lab/t_series/t01a/tests -q
```

The trial pins pyribs 0.12.0 and declares NumPy locally; neither is a new normal
Lab dependency. Restart Lab after installing. The setup page is
`/experiments/t01a`; it reads existing Lab profiles and templates and edits a
run-local request. The CLI accepts standalone request/profile JSON or
`--template-id` and `--profile-id` from a Lab database (active profile by
default). Use `--database-url` and `--output` to select the database and
parent directory for result folders. A seed asset wrapper or the inner document
is accepted.

Defaults: 1,000 evaluations, 60 search seconds, batches of 16, seed 42,
coordinate sigma 1.5 grid-index steps, hallway sigma 1.0 and 3 x 3 spatial
bins. Hallway layers are determined by preprocessing. Detailed diagnostics
are off. The archive is capped at 10,000 cells. No candidate score cutoff is
applied beyond configured critical checks; zero is eligible. Deadlines and
cancellation are cooperative: the current Core call may finish before
stopping. Started evaluations consume the count budget; skipped proposals do
not. Evaluation is sequential, not parallel.

## Measures and archive

The prepared grid and stable room IDs define a fixed vector of x/y grid
indexes for every room and reserved hallway, followed by hallway count.
Finite proposals are clamped and rounded to the nearest integer with halves
rounded up. Collisions are repaired in room order using the closest available
interior node in physical coordinates, with index order breaking ties. The
proposal is retained unchanged.

The archive uses (private centroid - public centroid) / floor size on x and
y, and the number of distinct retained hallway IDs. Public rooms are living,
dining and kitchen; private rooms are bedroom and attached bathroom. Centroids
weight room identities equally and omit other room types. Front is y=0.
The two position ranges are [-1, 1], while hallway cells represent integers
from zero through the prepared maximum. When either group is absent, the two
position dimensions each have one N/A cell. Coverage uses theoretical
capacity; some cells may be unreachable. Each cell preserves its highest
usable score. Diversity outside these measures is not guaranteed.

The first batch is randomly initialized. Empty archives retry random
initialization; populated archives use mutations of uniformly sampled
elites. The archive is updated after a batch, retaining only the actual
winning candidate per cell.

## Recorded results and visualization

Each run is saved under `fpg_lab/t_series/t01a/results/<run_id>/` unless an
alternate output parent is supplied. The version 2 manifest contains
effective inputs, provenance, settings, progress, archive, batch summaries
and lifecycle counts. `observations.jsonl` records individual evaluations
with source (random or mutation), batch ID, sampled parent evaluation ID
and parent score, and actual committed outcome. Parent sampling is observed
at the public pyribs archive API without additional random draws.
`history.jsonl` holds batch statistics; `current.json` is a bounded live
snapshot, possibly ahead of the last committed archive.

Lifecycle counts distinguish generated proposals from started evaluations.
Outcomes distinguish new cells, replacements, usable candidates that did
not improve the archive, rejected, failed, interrupted and uncommitted
candidates. In-batch competitors that lose to a higher-scoring candidate
are not counted as replacements. Skipped proposals are counted separately.

The workspace has four main views:

- Heatmap (default): a flattened archive with stable mixed-radix cell
  addresses. Dark blue indicates empty cells; occupied cells use a blue-to-red
  score scale. Coarse tiles show the maximum occupied score. Wheel to zoom,
  drag to pan, hover at readable zoom, and click to select an elite.
- Parallel: one colored line per retained elite using actual diversity
  descriptor values. Both archive views have a shared selection, run overview,
  searchable score-ranked candidate selector, best-elite shortcut and a
  shortcut to open the selected evaluation in Hint Maps. Parallel can isolate
  the selected line. Both preserve the viewport across live batch updates.
- Hint Maps: a discrete full-width timeline above a large pan/zoom canvas
  and playback/scoring inspector. Step through committed observations, play at
  configurable speeds, follow the latest result or jump to the best usable
  candidate. Raw/refined hints, removed hints, final routes, grid and labels
  are display layers; they never rerun or modify evaluation. Follow mode can
  show the newest uncommitted evaluation as a clearly labeled live preview.
  Only committed usable records can be exported. The replay index caches file
  offsets instead of loading or repeatedly scanning the entire observation log.
- Details: lifecycle, latest-batch mutation lineage, score/coverage/QD charts,
  stage timings and run totals.

The heatmap is a display projection, not a new search algorithm. Nearby
pixels need not represent similar candidates. Flattened padding cells are
not part of the archive. The existing 10,000-cell search safeguard and
three descriptor definitions are unchanged.

The live lineage graph displays up to 24 evaluations from the latest batch;
all evaluated parent links are saved for individual replay. Older runs can
still be inspected, but unavailable historical source and lineage are not
inferred. Legacy runs from the removed alternate engine are labelled as
such. Saved observations are not rewritten. Hint-map exports include the
refined candidate and matching specification; there is no solve action in
this trial. Use the relevant E/P experiments to evaluate solver feasibility.

## Research limits

First-run library compilation can materially affect elapsed time. Coverage
and scoring are not evidence of improved floor-plan feasibility. Evaluate
candidate search behavior and costs before adopting the trial. The original
two-engine smoke comparison does not establish quality improvement.

To remove the trial, stop Lab and any headless run, export any results worth
keeping, and delete this package. Its optional catalogue entry and routes
then disappear on restart. Core, E/P experiments, profiles and database
schema do not require it. Follow the [T-series policy](../../../docs/experiments/t.md).
