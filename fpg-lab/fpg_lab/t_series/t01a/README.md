# T01A - Quality-Diversity Candidate Search

T01A explores MAP-Elites and Gaussian mutation against the existing Optuna
candidate search. Its measures describe spatial arrangement; the existing Core
candidate scoring ranks candidates within each cell. CP-SAT is a separate,
optional evaluation. This is a research trial: no improvement has been established.

## Install and run

From `fpg-lab/` with the Lab virtual environment active:

```powershell
python -m pip install -r fpg_lab/t_series/t01a/requirements.txt
python -m fpg_lab.t_series.t01a --help
python -m fpg_lab.t_series.t01a --request seed/floor_plan_template.minimal.json --profile seed/system_configuration.default.json --evaluations 32 --seconds 60
python -m fpg_lab.t_series.t01a --request seed/floor_plan_template.minimal.json --profile seed/system_configuration.default.json --engine compare --evaluations 32 --seconds 60 --solver-attempts 1 --solver-seconds 5
```

The trial pins `ribs==0.12.0` and declares NumPy locally; neither is a new
normal Lab dependency. Restart Lab after installing. The setup page is
`/experiments/t01a`; it reads existing Lab profiles and templates and edits a
run-local request. The CLI accepts standalone request/profile JSON or
`--template-id` and `--profile-id` from a Lab database (active profile by default).
`--database-url` selects a database and `--output` selects the parent directory
for result folders. A seed asset wrapper or the inner document is accepted.
The `compare` engine runs both searches with the same configured inputs and
budgets; actual counts and times must be compared independently.

Defaults are 1,000 evaluations, 60 search seconds, batches of 16, seed 42,
coordinate sigma 1.5 grid-index steps, hallway sigma 1.0, 3 x 3 spatial bins,
five selected elites, no automatic solves and a 60-second separate solver
budget when enabled. Use `--help` for overrides. Detailed diagnostics are off.
The archive is capped at 10,000 cells. No candidate score cutoff is applied
beyond the configured critical checks; zero is eligible. Deadlines and
cancellation are cooperative: the current Core call may finish before stopping.
Started evaluations consume the count budget; skipped batch rows do not.

## Measures and output

The prepared grid and stable room IDs define a fixed vector of x/y grid indexes
for every room and reserved hallway, followed by hallway count. Finite proposals
are clamped and rounded to the nearest integer with halves rounded up. Collisions
are repaired in room order using the closest available interior node in physical
coordinates, with index order breaking ties. The proposal is retained unchanged.

The archive uses `(private centroid - public centroid) / floor size` on x and y,
and the number of distinct retained hallway IDs. Public rooms are living,
dining and kitchen; private rooms are bedroom and attached bathroom. Centroids
weight room identities equally and omit the other room types. Front is y=0.
The two position ranges are [-1, 1], while hallway cells represent integers
from zero through the prepared maximum. When either group is absent, the two
position dimensions each have one N/A cell. Coverage uses theoretical capacity;
some cells may be unreachable. A cell preserves its highest usable score.
The archive does not guarantee diversity outside these measures.

Each run is saved under `fpg_lab/t_series/t01a/results/<run_id>/` unless an
alternate output parent is supplied. `manifest.json` contains effective inputs,
provenance, settings, progress and elite records; `observations.jsonl` contains
evaluations and archive outcomes; `history.jsonl` holds batch statistics. `current.json` is a bounded live snapshot.
Files are local and ignored by Git. The workspace offers live maps, archive
slices, replay, comparison, statistics, portable hint-map export and bounded
initial solver attempts. A saved elite pairs the refined map and its matching
candidate-specific specification; export validates through the shared hint-map
contract. Solver status is the actual returned status, including unknown and
infeasible, and geometry is shown only when returned. Search and solver budgets
are separate. A stopped or failed run retains committed observations and elites.

## Research state and limitations

Phase 2 smoke validation used the seeded minimal template/profile, 32 evaluations,
60-second cooperative search limits and one solver attempt per engine. MAP-Elites
recorded 21 usable and 11 rejected candidates, 25% coverage and a best score of
82.16; Optuna recorded 22 usable and 10 rejected, 16.7% coverage and a best score
of 73.72. Both produced a feasible initial solver result. These are execution
checks from one seed, not evidence of quality improvement. Next, compare repeatable
runs across representative requests and equal candidate-count and elapsed-time
budgets, including solver outcomes. First-run library compilation can materially
affect elapsed time.

The first implementation uses sequential candidate evaluation, a single local
worker, and recorded batch outcomes. The archive view highlights observed batch changes but does not animate parent
lineage or interpolate mutations. Live and
replay views show routes and removed hints; approximate room footprints are not
invented. The comparison selector lists up to 100 recent elite choices; the
archive heatmap permits inspection of other cells. Result data is intended for
local research, not a stable interchange format; export a hint map when needed.

To remove the trial, stop Lab and any headless run, export any results worth
keeping, and delete this package. Its optional catalogue entry and routes then
disappear on restart; Core, E/P experiments, profiles and database schema do not
require it. Follow the [T-series policy](../../../docs/experiments/t.md).
