"""Bounded research probe; no production source, profiles, or default store writes.

Run with the project's Core and Lab dependencies installed. This intentionally
uses private builder APIs to expose timings/model size; it is not a product API.
The model/rules come from MA1's actual compiled configuration and local registry.
"""
from __future__ import annotations

from fpg_lab.foundation.configuration import read_config

import argparse
from dataclasses import replace
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import resource
import sys
from time import perf_counter

sys.dont_write_bytecode = True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--preset', choices=('average', 'default'), default='average')
    parser.add_argument('--hallways', type=int, default=2)
    parser.add_argument('--hallway-mode', choices=('fixed', 'solver'), default='fixed')
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--seconds', type=float, default=5)
    parser.add_argument('--seed', type=int, default=19)
    parser.add_argument('--cpu-count', type=int, default=2)
    parser.add_argument('--refinements', type=int, default=0)
    parser.add_argument('--downstream', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if hasattr(os, 'sched_getaffinity'):
        affinity = sorted(os.sched_getaffinity(0))[:args.cpu_count]
        os.sched_setaffinity(0, affinity)
    else:
        affinity = None
    imported_at = perf_counter()
    from ortools.sat.python import cp_model
    from fpg_core.floor_plan_solver import FloorPlanSolveRequest
    from fpg_core.floor_plan_solver.preparation import prepare_problem
    from fpg_core.floor_plan_solver.builder import build_model
    from fpg_core.floor_plan_solver.extractor import extract_floor_plan
    from fpg_core.floor_plan_solver.constraints.base import OBJECTIVE_SCALE
    from fpg_lab.experiments.m_series.ma1.runtime import Runtime
    from fpg_lab.experiments.m_series.ma1 import flow
    from fpg_lab.experiments.m_series.ma1.storage import ROOT, read_json
    from fpg_lab.experiments.m_series.ma1.constraints import build_registry
    from fpg_lab.foundation.serialization import to_jsonable
    from fpg_lab.foundation.core_integration.adapter import FpgCoreAdapter
    import_seconds = perf_counter() - imported_at
    result = {
        'arguments': {**vars(args), 'output': str(args.output)},
        'environment': {
            'python': platform.python_version(),
            'platform': platform.platform(),
            'versions': {n: version(n) for n in ('ortools', 'shapely', 'optuna', 'pydantic', 'nicegui', 'numpy')},
            'cpu_affinity': affinity,
            'memory_limit_enforced': False,
        },
        'import_seconds': import_seconds,
        'stages': [],
        'scope': 'Instrumented model/solver probe; excludes GUI server, flow.execute, result persistence and retries.',
    }
    runtime = Runtime(args.output / 'runtime')
    try:
        start = perf_counter()
        snapshot = flow.prepare(
            runtime, read_config(ROOT / f'requirements.{args.preset}.toml'),
            hallway_count=args.hallways, hallway_mode=args.hallway_mode,
            hallway_min=1, hallway_max=args.hallways,
            random_seed=args.seed, refinement_rounds=args.refinements,
        )
        result['ma1_prepare_seconds'] = perf_counter() - start
        result['snapshot_hash'] = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
        (args.output / 'snapshot.json').write_text(json.dumps(snapshot, indent=2))
        validated = runtime.validate_profile(snapshot['configuration'])
        initial, refine = flow.effective_profiles(
            validated.config, snapshot['coverage']['minimum_ratio'],
            random_seed=args.seed, selection=snapshot['hallway_selection'],
        )
        initial = replace(initial, solver=replace(initial.solver, num_search_workers=args.workers, max_time_seconds=args.seconds))
        refine = replace(refine, solver=replace(refine.solver, num_search_workers=args.workers))
        spec = flow.SPEC.validate_python(snapshot['input']['specification'])
        candidate_spec = spec
        result['effective_floor'] = to_jsonable(spec.floor)
        result['room_count'] = len(spec.rooms)
        result['effective_initial_profile'] = to_jsonable(initial)
        plan = None

        class Trace:
            def __init__(self, delegate, kind, ledger):
                self.delegate, self.kind, self.ledger = delegate, kind, ledger
                self.key = delegate.key
            def __getattr__(self, key):
                return getattr(self.delegate, key)
            def capture(self, function, context, settings):
                proto = context.model.Proto()
                v, c = len(proto.variables), len(proto.constraints)
                start = perf_counter()
                out = function(context, settings)
                elapsed = perf_counter() - start
                self.ledger.append({'kind': self.kind, 'key': self.key, 'seconds': elapsed,
                                    'variables_added': len(proto.variables)-v,
                                    'constraints_added': len(proto.constraints)-c})
                return out
            def apply(self, context, settings):
                return self.capture(self.delegate.apply, context, settings)
            def build_penalty(self, context, settings):
                return self.capture(self.delegate.build_penalty, context, settings)

        for index in range(args.refinements + 1):
            config = initial if index == 0 else refine
            stage = {'name': 'initial' if index == 0 else f'refinement_{index}', 'construction': []}
            request = FloorPlanSolveRequest(specification=candidate_spec if config.hallway_count_range is not None else spec,
                                            config=config, existing_floor_plan=plan if index else None)
            start = perf_counter()
            problem = prepare_problem(request)
            stage['prepare_problem_seconds'] = perf_counter()-start
            registry = build_registry()
            registry.hard = {k: Trace(v, 'hard', stage['construction']) for k,v in registry.hard.items()}
            registry.soft = {k: Trace(v, 'soft', stage['construction']) for k,v in registry.soft.items()}
            start = perf_counter()
            built = build_model(problem, config, registry)
            stage['build_model_seconds'] = perf_counter()-start
            proto = built.context.model.Proto()
            stage['variables'] = len(proto.variables)
            stage['constraints'] = len(proto.constraints)
            stage['model_stats'] = built.context.model.ModelStats()
            stage['model_text_sha256'] = hashlib.sha256(str(proto).encode()).hexdigest()
            stage['validation_error'] = built.context.model.Validate()
            solver = cp_model.CpSolver()
            sc = config.solver
            solver.parameters.max_time_in_seconds = sc.max_time_seconds
            solver.parameters.num_search_workers = sc.num_search_workers
            solver.parameters.cp_model_presolve = sc.cp_model_presolve
            solver.parameters.random_seed = sc.random_seed
            if sc.relative_gap_limit is not None:
                solver.parameters.relative_gap_limit = sc.relative_gap_limit
            solver.parameters.log_search_progress = True
            solver.parameters.log_to_stdout = False
            trace = []
            class Incumbents(cp_model.CpSolverSolutionCallback):
                def on_solution_callback(self):
                    trace.append({'wall_seconds': self.WallTime(),
                                  'objective': self.ObjectiveValue()/OBJECTIVE_SCALE,
                                  'bound': self.BestObjectiveBound()/OBJECTIVE_SCALE})
            with (args.output / f'{stage["name"]}.log').open('w') as log:
                solver.log_callback = lambda line: log.write(line+'\n')
                start = perf_counter()
                status = solver.Solve(built.context.model, Incumbents())
                stage['solve_call_seconds'] = perf_counter()-start
            solved = status in (cp_model.FEASIBLE, cp_model.OPTIMAL)
            stage.update(status=solver.StatusName(status), wall_seconds=solver.WallTime(),
                         objective=solver.ObjectiveValue()/OBJECTIVE_SCALE if solved else None,
                         bound=solver.BestObjectiveBound()/OBJECTIVE_SCALE,
                         branches=solver.NumBranches(), conflicts=solver.NumConflicts(),
                         incumbents=trace, response_stats=solver.ResponseStats())
            if solved:
                start = perf_counter()
                plan = extract_floor_plan(solver, built)
                stage['extract_seconds'] = perf_counter()-start
                (args.output / f'{stage["name"]}_plan.json').write_text(json.dumps(to_jsonable(plan), indent=2))
                if config.hallway_count_range is not None:
                    spec = flow.active_specification(candidate_spec, plan)
            result['stages'].append(stage)
            if index == 0 and not solved:
                break

        if plan is not None and args.downstream:
            adapter = FpgCoreAdapter(validated.config)
            start = perf_counter()
            post = adapter.post_process_floor_plan(spec, plan, debug=True)
            result['post_process_seconds'] = perf_counter()-start
            result['post_process_status'] = str(post.result.status)
            (args.output/'post_process.json').write_text(json.dumps(to_jsonable(post), indent=2))
            if post.result.floor_plan is not None:
                plan = post.result.floor_plan
                start = perf_counter()
                opened = adapter.generate_floor_plan_openings(plan, debug=True)
                result['opening_seconds'] = perf_counter()-start
                result['opening_status'] = str(opened.result.status)
                (args.output/'openings.json').write_text(json.dumps(to_jsonable(opened), indent=2))
                if opened.result.solved and opened.result.floor_plan is not None:
                    start = perf_counter()
                    scored = adapter.score_completed_floor_plan(opened.result.floor_plan, spec, debug=True)
                    result['evaluation_seconds'] = perf_counter()-start
                    result['evaluation'] = to_jsonable(scored.result)
                    (args.output/'scoring.json').write_text(json.dumps(to_jsonable(scored), indent=2))
    finally:
        runtime.close()
    usage = resource.getrusage(resource.RUSAGE_SELF)
    result['process_peak_rss_mib'] = usage.ru_maxrss / (1024 if sys.platform != 'darwin' else 1024**2)
    (args.output/'result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({k:v for k,v in result.items() if k not in ('effective_initial_profile','stages')}, default=str))
    for s in result['stages']:
        print(json.dumps({k:s[k] for k in ('name','variables','constraints','build_model_seconds','status','wall_seconds','objective','bound','incumbents')}))


if __name__ == '__main__':
    main()
