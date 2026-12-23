"""Check sampled output geometry against untouched and candidate models.

This is an independent original-model oracle, supplementary to algebraic proofs
and finite-domain tests. It does not prove unbounded equivalence or architectural
quality beyond the model. All geometry including absent hallway flags is fixed.
"""
from __future__ import annotations
import argparse
from dataclasses import replace
import json
import hashlib
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if hasattr(os, 'sched_getaffinity'):
    available = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, available[2:3] or available[:1])

from ortools.sat.python import cp_model
from fpg_core.floor_plan_solver import FloorPlanSolveRequest
from fpg_core.floor_plan_solver.preparation import prepare_problem
from fpg_core.floor_plan_solver.builder import build_model
from fpg_core.floor_plan_solver.constraints.base import OBJECTIVE_SCALE
from fpg_lab.experiments.m_series.ma1.constraints import build_registry
from benchmark import install_variant, load_case, RuleTrace


def resolve_record_path(value):
    """Resolve a recorded input after relocating the complete audit directory.

    Existing paths retain their original interpretation. Missing cloud/Windows
    absolute paths are rebased only through the named audit folder, never by an
    ambiguous basename search. Relative paths can also be rooted at HERE.
    """
    original = Path(value)
    if original.is_file():
        return original
    # Normalize separators so a Windows record can also be verified on Linux,
    # and a Linux record can be verified from an extracted Windows directory.
    parts = str(value).replace("\\", "/").split("/")
    markers = {HERE.name, "constraint_audit_20261215"}
    for index in range(len(parts)-1, -1, -1):
        if parts[index] in markers:
            candidate = HERE.joinpath(*parts[index+1:])
            try:
                candidate.resolve().relative_to(HERE.resolve())
            except ValueError:
                continue
            if candidate.is_file():
                return candidate
    candidate = HERE / original
    if not original.is_absolute() and candidate.is_file():
        return candidate
    raise FileNotFoundError(
        f"Cannot locate recorded input {value!r}. Keep the audit inputs/ and runs/ "
        f"directories together under {HERE}, or restore the original path."
    )


def check_model(problem, config, geometry, variant):
    restore = install_variant(variant)
    penalties = {}
    try:
        registry = build_registry()
        registry.soft = {k: RuleTrace(v,'soft',[],penalties) for k,v in registry.soft.items()}
        built = build_model(problem, config, registry)
    finally:
        restore()
    model_sha=hashlib.sha256(str(built.context.model.Proto()).encode()).hexdigest()
    for key, variables in built.context.room_variables.items():
        for name in ('present','x','y','width','length'):
            built.context.model.Add(getattr(variables,name) == geometry[key][name])
    solver=cp_model.CpSolver()
    solver.parameters.num_search_workers=1
    solver.parameters.max_time_in_seconds=3
    status=solver.Solve(built.context.model)
    solved=status in (cp_model.FEASIBLE,cp_model.OPTIMAL)
    return {'status':solver.StatusName(status),'seconds':solver.WallTime(),
            'unfixed_model_sha256':model_sha,
            'objective':solver.ObjectiveValue()/OBJECTIVE_SCALE if solved else None,
            'penalty_components_raw':{k:solver.Value(v) for k,v in penalties.items()} if solved else {}}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--glob',default='runs/*/result.json')
    parser.add_argument('--output',type=Path,default=HERE/'layout_verification.json')
    parser.add_argument('--require-source-match',action='store_true')
    args=parser.parse_args()
    old=json.loads(args.output.read_text()) if args.output.exists() else {'checks':[]}
    already={r['id'] for r in old['checks']}
    for path in sorted(HERE.glob(args.glob)):
        if path.parent.name in already:
            continue
        record=json.loads(path.read_text())
        if not record.get('solved'):
            continue
        current_hashes={name:hashlib.sha256((HERE/name).read_bytes()).hexdigest()
                        for name in record.get('variant_source_sha256',{})}
        source_match=current_hashes == record.get('variant_source_sha256',{})
        if args.require_source_match and not source_match:
            raise RuntimeError(f'Candidate source changed since timing: {path.parent.name}')
        case_args=dict(record['arguments'])
        for key in ('snapshot','refine_from','pin_result'):
            if case_args.get(key):
                case_args[key]=resolve_record_path(case_args[key])
        case_args['output']=HERE/'verification_runtime'
        snapshot,spec,config,plan,serialize=load_case(argparse.Namespace(**case_args))
        problem=prepare_problem(FloorPlanSolveRequest(specification=spec,config=config,existing_floor_plan=plan))
        reference=check_model(problem,config,record['geometry'],'baseline')
        candidate=reference if case_args['variant']=='baseline' else check_model(problem,config,record['geometry'],case_args['variant'])
        exact=(reference['status']=='OPTIMAL' and candidate['status']=='OPTIMAL'
               and abs(reference['objective']-candidate['objective']) < 1e-7)
        components_equal=(reference['penalty_components_raw']==candidate['penalty_components_raw'])
        # A search incumbent can retain a suboptimal auxiliary choice even when
        # its geometry is fixed. Record any improvement from optimal pinning.
        reported_gap=(record['objective']-reference['objective']) if exact else None
        row={'id':path.parent.name,'variant':case_args['variant'],'original':reference,
             'candidate':candidate,'same_pinned_optimal_objective':exact,
             'same_penalty_components':components_equal,
             'reported_objective':record['objective'],'reported_minus_pinned':reported_gap,
             'source_hash_matches_timed_code':source_match,'verification_source_sha256':current_hashes,
             'candidate_model_matches_timed':candidate['unfixed_model_sha256']==record['model_sha256'],
             'geometry_source':str(path.relative_to(HERE))}
        old['checks'].append(row)
        old['passed']=all(x['same_pinned_optimal_objective'] and x.get('same_penalty_components',
            x['original']['penalty_components_raw']==x['candidate']['penalty_components_raw'])
            and x['reported_minus_pinned']>=-1e-7 for x in old['checks'])
        args.output.write_text(json.dumps(old,indent=2))
        print(json.dumps({'id':row['id'],'pass':exact,'reported_minus_pinned':reported_gap}),flush=True)
        if not exact or not components_equal or reported_gap < -1e-7:
            raise RuntimeError('Original/candidate pinned-layout mismatch; inspect evidence before further use')


if __name__=='__main__':
    main()
