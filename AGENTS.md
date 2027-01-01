# FPG repository instructions

Core is the reusable library in `src/fpg_core/`; `fpg-lab/` is its experimental
consumer. Imports flow **Lab -> public Core APIs**, never Core -> Lab. Core must
install, test, and build without Lab, its dependencies, data, or environment.

## Start with the affected area

For development tasks, invoke [fpg-agent-operations](.agents/skills/fpg-agent-operations/SKILL.md) by default before exploration or implementation.

- Core task: inspect the feature's public exports, callers, and focused docs below.
  Review Lab only when the changed contract or observable behavior may affect it.
- Lab task: follow [Lab instructions](fpg-lab/AGENTS.md). Consult Core's consumer
  documentation and exports first; inspect internals when evidence requires it.
- Search narrowly and expand as needed. Do not load every document or scan both
  projects by default. Code and verified behavior take precedence over prose;
  correct stale guidance in the same change.

Skip fpg-lab/archive/ and generated fpg-lab/data/ in routine searches.
Consult the archive only on explicit request or for a specific historical
reference. See the [archive policy](fpg-lab/archive/README.md).

## Boundaries and project conventions

- Features expose supported operations through `__init__.py` / `api.py`.
  Cross-feature data belongs in `fpg_core.domain`; avoid private sibling imports.
- HTTP, UI, persistence, workers, file formats, and application orchestration belong
  to consumers. Do not move them into Core for Lab's convenience.
- Preserve room identities, enum semantics, hard constraints, and seeded behavior.
- In floor-plan visualizations and development diagrams, front is screen bottom,
  back is screen top, left and right match the screen. Core coordinates remain
  x increasing rightward and y increasing from front (0) toward back; flip y
  when drawing, never reinterpret geometry or zone coordinates.
  Examples use 10 units per metre; consumers own consistent unit conversion.
- Public contract changes are deliberate migrations with updated docs and tests.
  Avoid speculative abstractions, dependencies, and compatibility layers.
- Root `.venv` is for Core; `fpg-lab/.venv` installs Lab and this checkout's Core.

## Read by task

| Task | Relevant documentation |
| --- | --- |
| Use or change a public feature | [Consumer guide](docs/API_GUIDE.md), affected [feature contract](docs/reference/README.md) |
| Ownership and hand-offs | [Pipeline](docs/architecture/pipeline.md), [contracts](docs/architecture/contracts.md) |
| Algorithm invariants and rationale | Relevant [internal feature note](docs/README.md#internal-architecture-and-feature-notes) |
| Create or reshape a feature | [Feature development](docs/development/FEATURE_GUIDE.md) |
| Choose checks | [Verification](docs/development/verification.md) |
| Prepare an implementation plan | [Plan handoff guide](docs/development/implementation-plan-handoff.md) |
| Update documentation | [Maintenance](docs/development/documentation-maintenance.md) |

## Change completion

Assess documentation for every implementation change; update affected canonical
docs alongside code, or explain why no update is needed. Use the repository-local
`fpg-docs-maintenance` skill for synchronization or an explicitly requested audit.
Its [instructions](.agents/skills/fpg-docs-maintenance/SKILL.md) are readable by any
agent; skill tooling is optional.

Run focused checks proportional to impact. A Core change does not require running
Lab experiments automatically. Public consumer changes warrant affected caller
review, the cheap Lab verifier, and relevant regression checks. Long experiments
are research tools, selected when their results matter.

Before finishing, run `python tools/check_docs.py` and
`python tools/generate_public_api_manifest.py --check`. Regenerate the manifest
when exports or package metadata change. Record breaking changes in the
[changelog](docs/history/CHANGELOG.md). Report checks and remaining gaps accurately.

`docs/personal/` is user-owned scratch space, never project authority.



## Implementation Continuity and Completion

When the user authorizes implementation of a complete plan, treat all approved phases and deliverables as one execution scope.

- Maintain a checklist of outstanding requirements.
- Continue autonomously between implementation phases.
- Do not terminate execution after completing an intermediate milestone.
- Do not request repeated authorization for work already approved.
- Do not confuse passing tests with completing the requested functionality.
- Do not leave required functionality as placeholders or stubs.
- Before concluding, compare the actual implementation against the complete approved requirements.

Only stop when the authorized scope is complete, a genuine blocker prevents further progress, an execution limit is reached, or additional user permission is required.

When encountering a localized blocker, continue with independent remaining tasks where possible.

This rule does not override explicit requests for phased approval, implementation-only work, or mandatory permission boundaries.


## Technical Orchestration

For approved implementation plans, the primary agent acts as the senior
technical orchestrator, not the primary implementation worker. It owns
plan coverage, architectural decisions, dependencies, coordination,
integration, and final acceptance.

- Understand the full plan, resolve consequential ambiguity, and identify
  dependencies, risks, and acceptance criteria.
- Delegate substantial investigation, implementation, debugging, testing,
  documentation, and verification to `m_luna_worker`. Maintain delegation
  throughout the task lifecycle, including sequential work, corrections,
  integration, and final verification.
- Provide workers with relevant context, established decisions, clear
  ownership, constraints, and expected evidence. Avoid overlapping work
  and redundant investigation.
- Let workers resolve local issues independently. When blocked, provide
  targeted technical direction and return execution to the worker.
- Review results selectively. Reassign discovered issues to the appropriate
  worker instead of automatically implementing corrections yourself.
- Perform direct execution only for trivial changes or when delegation
  is demonstrably impractical or materially riskier.
- Track remaining requirements across worker rounds. Accept completion
  only when the full authorized scope is satisfied and supported by evidence.

Optimize for correctness and total usage cost, not maximum parallelism.
Reuse workers where practical, avoid redundant checks, and preserve
user approval boundaries and project verification requirements.

## Opt-in Task Completion Guard

For complete, multi-step implementation tasks, start the user prompt with
`# Implementation Task` or include `[task-guard]`. Ordinary prompts are not guarded.
The `UserPromptSubmit` and `Stop` hooks track only the main agent's current turn
using session-scoped temporary state in `.agents/toolkit/scratch/task-guard/`
(Git-ignored), retained across automatic continuation prompts and reset when a
different user prompt begins.

When the guard is active, append `<!-- task-guard:completed -->` at the end of
the final response only after the full approved scope and applicable checks are
complete. Only a genuine external blocker qualifies: provide a `BLOCKER:` line
describing the missing prerequisite, a `HUMAN_ACTION:` line specifying the
required action, then `<!-- task-guard:blocked -->`. Unfinished implementation,
testing, or review is not a blocker.
Never declare a partial implementation complete. The guard can request at most
three continuations; it cannot independently prove requirement completion.
Run Codex from the repository root so project-local commands resolve.
