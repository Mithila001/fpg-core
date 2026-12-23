# T01A - Quality-Diversity Candidate Search

Uses the official `fpg-core` checkout.

T01A is a removable research trial for MAP-Elites hint map search with Gaussian
mutation. It uses Core preprocessing, circulation refinement and evaluator
contracts with trial-local scoring policies. It does not run the floor-plan solver.
It is not yet a replacement for Core candidate search.

## Install and run

From `fpg-lab/` with the Lab virtual environment active:

```powershell
python -m pip install -e ".[trials]"
python -m fpg_lab.experiments.t_series.t01a --help
python -m fpg_lab.experiments.t_series.t01a --request src/fpg_lab/foundation/defaults/floor_plan_template.minimal.json --evaluations 32 --seconds 60
python -m pytest src/fpg_lab/experiments/t_series/t01a/tests -q
```

The trial pins pyribs 0.12.0 and declares NumPy locally; neither is a new normal
Lab dependency. Restart Lab after installing. The setup page is
`/experiments/t01a`; it reads saved request templates and the dedicated
`system_configuration.experimental.json` beside this README on each run start.
The setup page remembers its request, selected template and search settings in
the current browser tab's session, including when returning from a run. These
drafts do not change saved templates or the trial profile.
The CLI uses the same file by default. Use `--profile` or `--profile-id`
explicitly for a comparison profile and `--request` or `--template-id` for input.
Template and comparison-profile IDs come from `config/local/trial-catalog.json`.
Use `--output` to select a custom result folder.
A seed asset wrapper or the inner document is accepted.

Defaults: 1,000 evaluations, 60 search seconds, batches of 16, seed 42,
coordinate sigma 1.5 grid-index steps, hallway sigma 1.0 and three bins per
applicable continuous descriptor. Hallway layers are determined by preprocessing. Detailed diagnostics
are off. The archive is capped at 10,000 cells. No candidate score cutoff is
applied beyond configured critical checks; zero is eligible. Deadlines and
cancellation are cooperative: the current Core call may finish before
stopping. Started evaluations consume the count budget; skipped proposals do
not. Evaluation is sequential, not parallel.

## Experimental configuration and scoring

The local file copies the main configuration structure for Phase 1 only:
preprocessing, candidate search (baseline reference), candidate circulation and
candidate scoring. It is a separate experimental configuration, not a database
profile or a file to import into the shared profile editor. The Core codec
validates shared Phase 1 sections; T01A validates and applies its local settings.
Changes apply on the next run; saved runs retain their effective JSON and hash.
The main seed, Core and E/P behavior are unchanged. Compare the two JSON files
before any deliberate promotion.

- Critical and functional (shared schema category `quality`) scores are separate.
  All applicable critical evaluators must pass; their normalized weighted score
  describes proximity to passing but cannot compensate for a failed check.
  All enabled functional evaluators are still scored for diagnostics; this trial
  does not short-circuit on critical failure. Only
  passing candidates enter the valid archive, ranked by functional score.
- Exterior clearance is critical at 100. Every applicable rule must be fully
  unobstructed: veranda front, garage front, at least one kitchen or hallway
  rear. Absent room types make a rule inapplicable. The original projection
  diameter and obstruction logic remain; no exterior distance penalty or
  clearance_width setting is introduced. The shared Core constructor's legacy
  argument remains outside this trial.
- Spatial occupancy uses existing allocated room areas and hallway widths.
  `footprint_area_scale` is an area fraction in (0, 1], default 1.0.
  `scaling_exempt_room_types` defaults to hallway; these rooms still participate
  in overlap/overflow scoring. Only the occupancy circles are scaled (radius
  multiplied by the square root); other evaluators use their original footprints.
- Functional group purity retains MST/hull and compactness calculations. Groups:
  private (bedroom, attached bathroom; accepts bathroom/hallway), daily living
  (kitchen, dining, living; accepts bathroom/hallway/garage), and entrance
  (veranda, garage, living; accepts hallway). Acceptable intruders do not
  participate in the group's MST or intrusion penalty. Missing types are
  optional; fewer than two actual members makes a group inapplicable.
- Zone suitability and circulation quality remain functional and unchanged.
  Spatial distribution remains disabled.

**Orientation convention:** All floor-plan and hint-map visualizations and
development diagrams place the front at the screen bottom, back at the screen
top, left at screen left, and right at screen right. Core coordinates remain
x increasing rightward, y increasing from front (0) toward back; screen
rendering reverses the y axis. Zone row 1 is the front/bottom row.

## Measures and archive

The prepared grid and stable room IDs define a fixed vector of x/y grid
indexes for every room and reserved hallway, followed by hallway count.
Finite proposals are clamped and rounded to the nearest integer with halves
rounded up. Collisions are repaired in room order using the closest available
interior node in physical coordinates, with index order breaking ties. The
proposal is retained unchanged.

The archive measures seven descriptors after Core circulation refinement.
Public rooms are living, dining and kitchen; private rooms are bedroom and
attached bathroom. Each room identity contributes one centroid. Front is y=0.

| Descriptor | Archive range | Default bins |
| --- | --- | --- |
| Horizontal private-public centroid difference / floor width | -0.5 to 0.5 | 3 |
| Vertical private-public centroid difference / floor length | -0.5 to 0.5 | 3 |
| Distinct retained hallway IDs | 0 to prepared maximum | One per count |
| Garage centroid X / floor width | 0 to 1 | 3 |
| Veranda centroid X / floor width | 0 to 1 | 3 |
| Non-hallway mean pairwise centroid distance / floor diagonal | 0 to 1 | 3 |
| Retained hallway mean pairwise centroid distance / floor diagonal | 0 to 1 | 3 |

Relative position values retain their physical range [-1, 1]; pyribs assigns
values outside the effective archive range to the outer bins. Missing groups,
garage, veranda, fewer than two non-hallway rooms, or a prepared hallway
maximum below two collapse the affected dimensions to one N/A bin. With
fewer than two retained hallways, spread is recorded as null and uses zero
only as an archive coordinate; other spread bins in those layers are unreachable.
Multiple garage or veranda room identities contribute equally to their
respective centroid. These are diversity descriptors, not scoring rules.
Coverage uses theoretical capacity; some cells may be unreachable. With
four hallway count layers and all descriptors applicable, the defaults give
2,916 cells. The 10,000-cell safeguard is retained; reduce configurable bin
counts if necessary. Spread ranges are provisional pending observed distributions.
Each cell preserves its highest usable score. Diversity outside these measures
is not guaranteed.

The first batch is randomly initialized. While the valid archive is empty,
alternate random retries with Gaussian mutations of the best rejected candidate
(highest critical score, then functional score), when one exists. This is a
bounded, separate fallback parent; rejected candidates never enter the valid
archive. Once the archive is populated, mutations sample valid elites uniformly.
The archive is updated after a batch, retaining only the actual winning
candidate per cell. A fully rejected batch with an empty archive is recorded
without submitting invalid sentinels to pyribs; the next batch retries normally.
If the budget expires without passing candidates, the run finishes as
`no_usable_candidate`, not a runtime failure.

## Recorded results and visualization

Each run is saved under `data/t01a/<run_id>/` unless an
alternate output parent is supplied. The version 3 manifest contains
effective inputs, provenance, settings, archive axis metadata, progress, archive,
batch summaries and lifecycle counts. Earlier manifests retain their original
three-axis ranges and are still viewable. `observations.jsonl` records individual evaluations
with source (random or mutation), batch ID, sampled parent evaluation ID
and parent score/type, and actual committed outcome. Rejected fallback parents
are identified by the critical score type. Both score categories and each
clearance rule outcome are recorded in the scoring result and replay inspector.
Valid elite sampling is observed at the public pyribs archive API.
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
  candidate (or inspect the best rejected candidate if the valid archive is
  empty). The run overview reports critical rejection counts and the best
  rejected critical score even during live evaluation. Raw/refined hints,
  removed hints, final routes, grid and labels
  are display layers; they never rerun or modify evaluation. Follow mode can
  show the newest uncommitted evaluation as a clearly labeled live preview.
  Only committed usable records can be exported. The replay index caches file
  offsets instead of loading or repeatedly scanning the entire observation log.
- Details: lifecycle, latest-batch mutation lineage, score/coverage/QD charts,
  stage timings and run totals.

The heatmap is a display projection, not a new search algorithm. Nearby
pixels need not represent similar candidates. Flattened padding cells are
not part of the archive. The existing 10,000-cell search safeguard remains in place. Both archive views
use the recorded axis definitions and show actual descriptor values; the parallel
view omits the undefined hallway-spread segment for candidates with fewer than two halls.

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
schema do not require it. Follow the [T-series policy](../../../../../docs/experiments/t.md).
