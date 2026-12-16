# M-A-2 architecture

M-A-2 is an independent Lab experiment derived from MA1. Its interactive and
Python entry points use the same local generation pipeline. Its policies and
configuration belong to MA2, while solver, post-processing, opening and scoring
capabilities come from supported Core APIs and compatible Lab utilities.

## Execution and ownership

`pipeline.generate` validates and resolves the caller's configuration, prepares
requirements and hallway selection, then executes initial solving, optional
refinement, post-processing, openings and evaluation. `prepare_generation` and
`execute_generation` expose those two steps for the interactive flow. The
pipeline takes data as parameters and returns data in memory. It creates no
server, worker, store or run record. An optional callback reports checkpoints
and may interrupt execution.

The interactive runtime owns the process lock, local JSON state and background
worker. The flow stores a prepared snapshot before submitting execution. Its
callback saves intermediate cases and checks for cancellation. Run pages read
those records for progress, diagnostics and visualization. A manual retry
reuses the prepared snapshot, including its resolved seed and configuration.
Automatic feasibility attempts use successive seeds and stop early on proven
infeasibility or an invalid model.

Local profile validation compiles MA2 room sizing and opening policy before
resolving Core configuration. The Lab codec's `ma1` flow selector is reused
internally for the compatible set of Core sections. It does not make MA2 depend
on the MA1 package or its data. Saved profiles and requirement presets belong to
MA2's local store. Direct callers supply their own dictionaries and own any
persistence of inputs and outputs.

## Results and failures

The headless entry point reports invalid inputs in its result. The interactive
preparation entry point still raises validation errors. Execution records
attempts and stage documents as they become available. A post-processing
failure retains the available geometry.
Unsuccessful refinement retains the latest successful geometry. An opening
failure retains post-processed geometry and leaves evaluation unavailable.
Successful openings allow official evaluation, which can be completed, invalid
or error. Evaluation failure preserves the generated plan. The headless result
uses `partial` for opening and evaluation execution failures. The interactive
store retains its existing status values, so inspect the individual statuses.

The direct result includes a Core floor plan when available, evaluation,
stage timings, preprocessing and total duration, and the resolved snapshot.
Early setup failure or interruption leaves unavailable fields as `None` or
empty collections. Inspect `cases` and `error` for details. Diagnostic
collection is optional for direct callers. The interactive path enables it to
support inspection. Headless callers are responsible for serialization and
persistence when needed.

The [MA1 generation](ma1-generation.md), [post-processing](ma1-post-processing.md)
and [evaluation](ma1-evaluation.md) documents explain inherited design rationale.
They are references for the shared design, not MA2 storage or API contracts.
