"""Serial, source-pinned MA1 solver formulation experiments.

Private APIs are intentional research instrumentation. No production files or
defaults are modified. Every variant uses the same hard rules, objective, units,
budget and seed as its control. Run one process at a time.
"""
from __future__ import annotations

from fpg_lab.foundation.configuration import read_config

import argparse
from collections import Counter
from dataclasses import replace
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
try:
    import resource
except ImportError:  # Windows does not provide the Unix resource module.
    resource = None
import sys
from time import perf_counter, process_time, time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[7]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def install_variant(name):
    """Compose explicit research patches; each token is module:switch."""
    restores = []
    if name != "baseline":
        if sum(token.startswith("hard:") for token in name.split("+")) > 1:
            raise ValueError("Use hard:all_hard, not multiple hard hooks (each install restores the prior one)")
        try:
            for token in name.split("+"):
                module, mode = token.split(":", 1)
                package = __import__(module + "_candidates")
                restore = package.install(mode)
                restores.append(restore)
        except BaseException:
            for restore in reversed(restores):
                restore()
            raise
    return lambda: [restore() for restore in reversed(restores)]


def load_case(args):
    from fpg_lab.experiments.m_series.ma1.runtime import Runtime
    from fpg_lab.experiments.m_series.ma1 import flow
    from fpg_lab.experiments.m_series.ma1.storage import ROOT, read_json
    from fpg_lab.foundation.serialization import to_jsonable
    runtime = Runtime(args.output / "runtime")
    try:
        if args.snapshot:
            snapshot = json.loads(args.snapshot.read_text())
        else:
            snapshot = flow.prepare(runtime, read_config(ROOT / f"requirements.{args.preset}.toml"),
                                    hallway_count=2, random_seed=args.seed)
        validated = runtime.validate_profile(snapshot["configuration"])
        initial, refinement = flow.effective_profiles(
            validated.config, snapshot["coverage"]["minimum_ratio"],
            snapshot.get("initial_time_limit"), args.seed, snapshot.get("hallway_selection"))
        spec = flow.SPEC.validate_python(snapshot["input"]["specification"])
        profile = initial
        plan = None
        if args.refine_from:
            from pydantic import TypeAdapter
            from fpg_core.domain import FloorPlan
            prior = json.loads(args.refine_from.read_text())
            plan = TypeAdapter(FloorPlan).validate_python(prior.get("floor_plan", prior))
            profile = refinement
            if profile.hallway_count_range is None:
                spec = flow.active_specification(spec, plan)
        profile = replace(profile, solver=replace(profile.solver,
            num_search_workers=args.workers, max_time_seconds=args.seconds, random_seed=args.seed))
        return snapshot, spec, profile, plan, to_jsonable
    finally:
        runtime.close()


class RuleTrace:
    def __init__(self, delegate, kind, rows, penalties):
        self.delegate, self.kind, self.rows, self.penalties = delegate, kind, rows, penalties
        self.key = delegate.key
    def __getattr__(self, name):
        return getattr(self.delegate, name)
    def capture(self, action, context, settings):
        p = context.model.Proto()
        v, c = len(p.variables), len(p.constraints)
        started = perf_counter()
        value = action(context, settings)
        self.rows.append(dict(kind=self.kind, key=self.key, seconds=perf_counter()-started,
                              variables_added=len(p.variables)-v, constraints_added=len(p.constraints)-c))
        if self.kind == "soft":
            self.penalties[self.key] = value
        return value
    def apply(self, context, settings):
        return self.capture(self.delegate.apply, context, settings)
    def build_penalty(self, context, settings):
        return self.capture(self.delegate.build_penalty, context, settings)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--preset", choices=("average", "default"), default="average")
    parser.add_argument("--variant", default="baseline")
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--seed", type=int, default=19)
    parser.add_argument("--cpus", default="0,1")
    parser.add_argument("--refine-from", type=Path)
    parser.add_argument("--pin-result", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    affinity_requested = [int(x) for x in args.cpus.split(",")] if args.cpus else None
    if hasattr(os, "sched_setaffinity") and args.cpus:
        os.sched_setaffinity(0, affinity_requested)
        affinity_status = "applied"
    else:
        affinity_status = "unsupported_on_this_platform" if args.cpus else "not_requested"
    affinity = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
    imported = perf_counter()
    from ortools.sat.python import cp_model
    from fpg_core.floor_plan_solver import FloorPlanSolveRequest
    from fpg_core.floor_plan_solver.preparation import prepare_problem
    from fpg_core.floor_plan_solver.builder import build_model
    from fpg_core.floor_plan_solver.extractor import extract_floor_plan
    from fpg_core.floor_plan_solver.constraints.base import OBJECTIVE_SCALE
    from fpg_lab.experiments.m_series.ma1.constraints import build_registry
    snapshot, spec, config, previous, serialize = load_case(args)
    result = {"arguments": {k: str(v) if isinstance(v, Path) else v for k,v in vars(args).items()},
              "source_commit": "8ca1cbf3c6b677981b59ee9d41060836133bcee6",
              "environment": {"python": platform.python_version(), "platform": platform.platform(),
                              "ortools": version("ortools"), "affinity": affinity,
                              "affinity_requested": affinity_requested,
                              "affinity_status": affinity_status,
                              "peak_rss_available": resource is not None,
                              "memory_limit_enforced": False},
              "scope": "MA1 initial or refinement solve only; excludes UI, persistence, openings and evaluation",
              "snapshot_sha256": digest(snapshot), "effective_profile": serialize(config),
              "specification_sha256": digest(serialize(spec)),
              "floor": serialize(spec.floor), "room_count": len(spec.rooms),
              "imports_and_input_setup_seconds": perf_counter()-imported,
              "benchmark_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "variant_source_sha256": {}, "construction": []}
    for token in args.variant.split("+"):
        if token != "baseline":
            path = HERE / (token.split(":", 1)[0] + "_candidates.py")
            result["variant_source_sha256"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            if token.startswith("contact:"):
                dependency = HERE / "geometry_candidates.py"
                result["variant_source_sha256"][dependency.name] = hashlib.sha256(dependency.read_bytes()).hexdigest()
    request = FloorPlanSolveRequest(specification=spec, config=config, existing_floor_plan=previous)
    started = perf_counter()
    problem = prepare_problem(request)
    result["prepare_seconds"] = perf_counter()-started
    restore = install_variant(args.variant)
    penalties = {}
    try:
        registry = build_registry()
        registry.hard = {k: RuleTrace(v,"hard",result["construction"],penalties) for k,v in registry.hard.items()}
        registry.soft = {k: RuleTrace(v,"soft",result["construction"],penalties) for k,v in registry.soft.items()}
        started = perf_counter()
        built = build_model(problem, config, registry)
        result["build_seconds"] = perf_counter()-started
    finally:
        restore()
    model = built.context.model
    proto = model.Proto()
    result.update(variables=len(proto.variables), constraints=len(proto.constraints),
                  model_stats=model.ModelStats(), validation_error=model.Validate(),
                  model_sha256=hashlib.sha256(str(proto).encode()).hexdigest())
    if args.pin_result:
        fixed = json.loads(args.pin_result.read_text())["geometry"]
        for key, variables in built.context.room_variables.items():
            values = fixed[key]
            for attr in ("present", "x", "y", "width", "length"):
                model.Add(getattr(variables,attr) == values[attr])
        result["pinned_geometry_source"] = str(args.pin_result)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = config.solver.max_time_seconds
    solver.parameters.num_search_workers = config.solver.num_search_workers
    solver.parameters.random_seed = config.solver.random_seed
    solver.parameters.cp_model_presolve = config.solver.cp_model_presolve
    if config.solver.relative_gap_limit is not None:
        solver.parameters.relative_gap_limit = config.solver.relative_gap_limit
    solver.parameters.log_search_progress = True
    solver.parameters.log_to_stdout = False
    incumbents = []
    class Incumbents(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            incumbents.append({"seconds": self.WallTime(), "objective": self.ObjectiveValue()/OBJECTIVE_SCALE,
                               "bound": self.BestObjectiveBound()/OBJECTIVE_SCALE})
    with (args.output/"solver.log").open("w") as log:
        solver.log_callback = lambda line: log.write(line+"\n")
        result["solve_started_unix"] = time()
        started, cpu_started = perf_counter(), process_time()
        status = solver.Solve(model, Incumbents())
        result["solve_seconds"] = perf_counter()-started
        result["cpu_seconds"] = process_time()-cpu_started
        result["solve_finished_unix"] = time()
    solved = status in (cp_model.FEASIBLE, cp_model.OPTIMAL)
    result.update(status=solver.StatusName(status), solved=solved,
                  objective=solver.ObjectiveValue()/OBJECTIVE_SCALE if solved else None,
                  bound=solver.BestObjectiveBound()/OBJECTIVE_SCALE,
                  first_feasible_seconds=incumbents[0]["seconds"] if incumbents else None,
                  branches=solver.NumBranches(), conflicts=solver.NumConflicts(),
                  incumbents=incumbents, response_stats=solver.ResponseStats())
    if solved:
        started = perf_counter()
        result["floor_plan"] = serialize(extract_floor_plan(solver,built))
        result["extract_seconds"] = perf_counter()-started
        result["geometry"] = {key:{attr:solver.Value(getattr(v,attr)) for attr in
            ("present","x","y","width","length")} for key,v in built.context.room_variables.items()}
        result["penalty_components_raw"] = {key:solver.Value(expr) for key,expr in penalties.items()}
    result["peak_rss_mib"] = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                              / (1024**2 if sys.platform == "darwin" else 1024)) if resource is not None else None
    result["total_core_seconds"] = sum(result.get(k,0) for k in
        ("prepare_seconds","build_seconds","solve_seconds","extract_seconds"))
    (args.output/"result.json").write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ("status","objective","first_feasible_seconds",
        "variables","constraints","build_seconds","solve_seconds","cpu_seconds","peak_rss_mib")}))


if __name__ == "__main__":
    main()
