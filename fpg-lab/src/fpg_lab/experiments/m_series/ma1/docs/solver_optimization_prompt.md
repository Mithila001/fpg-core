# Prompt for the local AI coding agent

I want an independent, evidence-based optimization evaluation of MA1, with working experimental candidates where justified. The goal is the maximum practical reduction in computation time for floor-plan generation and solver refinement while preserving the intended application behavior, architectural quality and meaningful solution diversity. This stage should leave me with credible findings and reviewable candidates for later integration; it does not authorize changes to the live implementation.

## Application context and desired outcome

FPG-Core is the reusable computational package, and MA1 is its experimental consumer in FPG Lab. Follow the repository's applicable instructions and preserve its package boundaries and public contracts. The main interest is CP-SAT generation and refinement. Changes to preprocessing are also relevant when they can materially improve generation. You decide what evidence and related code are necessary to understand the real cost and consequences; do not assume a particular bottleneck or optimization technique.

Current local generations reportedly take approximately one to two minutes on a Ryzen 5600G. That is an observation to investigate, not an established measurement of one solver call. A future deployment may have only two vCPUs and 2 GB RAM on Ubuntu. Seek useful improvements on the current application while making resource implications clear. Do not claim this VM is supported, or equate your environment with it, without suitable evidence. There is no fixed speedup target: I want the strongest practical improvement supported by your investigation.

Expected inputs vary in floor boundary and room requirements. My initial learning use case will cover medium-sized layouts and a small family of common room templates, probably fewer than ten, with configured room size ranges held fixed. These examples describe the application; they are not permission to specialize the solver to one template or discard supported cases.

Eventually, normal generation should start without hint-point locations, and RL-assisted generation should use AI-generated locations as hints into the same generation setup. The learner is intended to improve efficiency and possibly final quality. Preserve this shared-generation intent without implementing RL now or weakening the ordinary solver on the assumption that a future learner will compensate. I am also uncertain how substantial refinement movement affects the usefulness of hints. Treat that as an open concern, not permission to disable refinement or intentionally lower quality.

## Non-negotiable boundaries

Create one new, disposable subdirectory under `fpg-lab/src/fpg_lab/experiments/m_series/ma1/`. You may create and modify anything **inside that chosen subdirectory only**. Keep experimental code, copied variants, scripts, reports, logs, outputs and generated working data there. Everything outside it is read-only, including existing source, configuration, saved profiles and runs, tests, project instructions, skills, and Serena configuration or memories. Ensure invoked tools do not silently write outside this boundary. Deleting the experimental directory later must leave the existing application unchanged and usable.

You may inspect the full repository and relevant existing data, research public internet sources, and test independently chosen ideas within that workspace. Architectural alternatives and internal redesigns are welcome as isolated experiments. Do not promote a candidate into production files, change shared APIs, commit, push, or alter the active application's state. Explain the integration consequences of promising candidates instead.

Preserve hard-rule semantics, soft-preference intent, numerical and geometric correctness, room identity relationships, useful diagnostics and meaningful diversity. A change is not a successful optimization merely because it finishes sooner by doing less useful work, failing more often, or lowering the quality standard. Clearly separate equivalent computational improvements from proposals that change behavior or accept tradeoffs. The existing MA1 evaluator is usable but still developing and is not guaranteed to reflect all intended quality requirements; it must not be the sole authority for accepting a result.

## Available support and investigative freedom

The project already contains these skills:

- `.agents/skills/benchmark-optimization-loop/SKILL.md`
- `.agents/skills/python-performance-optimization/SKILL.md`

Read and use them where they strengthen the work. Their workflows do not expand the permissions above, including any suggestion to promote a winner. Serena MCP is already connected to this project; use its available capabilities where useful for understanding symbols, relationships and change impact, respecting the same write boundary.

Optional background research is available at `fpg-lab/src/fpg_lab/experiments/m_series/ma1/docs/solver_optimization_research.md`. It is an independent, version-specific knowledge resource, not an authoritative diagnosis, prescribed search space or implementation plan. Challenge, ignore or extend it. Current code and verified runtime behavior take precedence; saved effective inputs may differ from checked-in defaults.

Choose your own investigative approach and a reasonable bounded experiment budget, state that budget, and proceed autonomously within these rules. Ask only when a material decision genuinely exceeds the authorized scope. Do not narrow the investigation to a predetermined list of techniques.

## What I need back

Provide a concise assessment backed by reproducible evidence in the experimental directory: what improved, what did not, how confidence was established, and what remains uncertain. Include the relevant baseline and candidate conditions, commands and versions, failed attempts and resource costs, and quality/diversity limitations. Rank recommendations by demonstrated value, confidence and integration consequences; distinguish measurements from hypotheses and behavior-changing tradeoffs from equivalent improvements. If the evidence does not support a claimed benefit, say so. The result should let us make an informed integration decision without mistaking an isolated experiment for a production-ready optimization.
