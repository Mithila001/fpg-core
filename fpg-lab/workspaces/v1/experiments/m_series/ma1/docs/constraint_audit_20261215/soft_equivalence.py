"""Independent bounded checks of the isolated exact objective formulations."""
from __future__ import annotations

from fractions import Fraction
from itertools import combinations, product
import json
import os
from pathlib import Path
from types import SimpleNamespace

if hasattr(os, "sched_getaffinity"):
    cpus = sorted(os.sched_getaffinity(0))
    if len(cpus) > 2:
        os.sched_setaffinity(0, cpus[2:4])

from ortools.sat.python import cp_model
from fpg_core.floor_plan_solver.constraints import base
from fpg_core.floor_plan_solver.constraints import h_fully_shared_wall as shared
from soft_candidates import (
    _ceil_linear, _ceil_product, grouped_shared_wall_penalty,
    axis_best_shared_wall_penalty, install,
)


class Context:
    def __init__(self, model, *, factor=1):
        self.model = model
        self.problem = SimpleNamespace(
            floor=SimpleNamespace(width=13, length=17),
            scale=SimpleNamespace(factor=factor),
        )
        self.counter = 0

    def new_name(self, name, *parts):
        self.counter += 1
        return f"{name}_{self.counter}"


def ceil(n, d):
    return (n + d - 1) // d


def group_scores(w, h, contact, count, arrangement, tolerance, present):
    lengths = (w, h, w, h)
    rows = []
    for group in combinations(range(4), count):
        if count == 2 and arrangement == "adjacent" and group[1] - group[0] == 2:
            continue
        denominator = max(1, sum(lengths[i] for i in group))
        absent = sum(present and contact[i] == 0 for i in group)
        excess = max(sum(lengths[i] - contact[i] for i in group) - tolerance,
                     absent, 0)
        rows.append((denominator, excess))
    original = min(ceil(base.PENALTY_MAX * n, d) for d, n in rows)
    groups = {}
    for d, n in rows:
        groups[d] = min(n, groups.get(d, n))
    grouped = min(ceil(base.PENALTY_MAX * n, d) for d, n in groups.items())
    coefficient_groups = {
        (sum(i % 2 == 0 for i in group), sum(i % 2 == 1 for i in group))
        for group in combinations(range(4), count)
        if not (count == 2 and arrangement == "adjacent" and group[1] - group[0] == 2)
    }
    simplified = []
    for nx, ny in coefficient_groups:
        selected = []
        for choices, number in (((contact[0], contact[2]), nx),
                                ((contact[1], contact[3]), ny)):
            selected.extend(sorted(choices, reverse=True)[:number])
        total = nx*w + ny*h
        missing = sum(present and value == 0 for value in selected)
        excess = max(total - sum(selected) - tolerance, missing, 0)
        simplified.append(ceil(base.PENALTY_MAX*excess, max(1, total)))
    assert original == min(simplified)
    return original, grouped


def algebra_checks():
    count = 0
    for w, h in product(range(1, 6), repeat=2):
        lengths = (w, h, w, h)
        choices = [sorted({0, length // 2, length}) for length in lengths]
        for contact in product(*choices):
            for sides, arrangement in ((1, "any"), (2, "any"), (2, "adjacent"),
                                       (3, "adjacent"), (4, "adjacent")):
                for tolerance in (0, 1, 20):
                    original, grouped = group_scores(
                        w, h, contact, sides, arrangement, tolerance, True
                    )
                    assert original == grouped
                    count += 1
    for sides in range(1, 5):
        original, grouped = group_scores(
            0, 0, (0, 0, 0, 0), sides, "adjacent", 0, False
        )
        assert original == grouped == 0
        count += 1
    return count


def encoding_case(width, height, contact, count, arrangement, tolerance,
                  *, present=True, factor=1, repeat_rule=False):
    model = cp_model.CpModel()
    context = Context(model, factor=factor)
    room = SimpleNamespace(
        room=SimpleNamespace(id_key="room1"),
        width=model.NewConstant(width), length=model.NewConstant(height),
        present=model.NewBoolVar("present"),
    )
    model.Add(room.present == present)
    rule = {"minimum_shared_sides": count, "arrangement": arrangement,
            "uncovered_length_tolerance": tolerance}
    contacts = tuple(model.NewConstant(i) for i in contact)
    rows = [(room, contacts, rule)] * (2 if repeat_rule else 1)
    old_groups = shared._shared_wall_groups
    try:
        shared._shared_wall_groups = lambda *_: iter(rows)
        original = shared.SoftFullySharedWallConstraint().build_penalty(context, {})
        grouped = grouped_shared_wall_penalty(None, context, {})
        axis_best = axis_best_shared_wall_penalty(None, context, {})
    finally:
        shared._shared_wall_groups = old_groups
    assert not model.Validate(), model.Validate()
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 0.25
    status = solver.Solve(model)
    assert status == cp_model.OPTIMAL, solver.StatusName(status)
    raw_tolerance = min(Fraction(str(tolerance)) * factor // 1, 60)
    expected, _ = group_scores(width, height, contact, count, arrangement,
                               raw_tolerance, present)
    if not present:
        expected = 0
    assert solver.Value(original) == solver.Value(grouped) == solver.Value(axis_best) == expected, (
        width, height, contact, count, solver.Value(original), solver.Value(grouped), expected
    )


def encoding_checks():
    count = 0
    for sides, arrangement in ((1, "any"), (2, "any"), (2, "adjacent"),
                               (3, "adjacent"), (4, "adjacent")):
        for width, height in ((3, 7), (7, 3), (4, 4)):
            for contact in ((0, 0, 0, 0), (width, height, width, height),
                            (width, 0, width // 2, height // 2),
                            (0, height, width, height // 2)):
                for tolerance, factor in ((0, 1), (2.9, 1), (0.21, 10), (100, 1)):
                    encoding_case(width, height, contact, sides, arrangement,
                                  tolerance, factor=factor)
                    count += 1
        encoding_case(0, 0, (0, 0, 0, 0), sides, arrangement, 0, present=False)
        encoding_case(3, 7, (3, 0, 1, 3), sides, arrangement, 1, repeat_rule=True)
        count += 2
    return count


def ceil_checks():
    count = 0
    # Solve a whole array of fixed independent cases together; include numerator
    # values just below/at/above multiples and the legal negative boundary.
    model = cp_model.CpModel()
    context = Context(model)
    expected = []
    for d in (1, 2, 3, 7, 10, 53, 1000):
        for n in sorted({1-d, 0, 1, d-1, d, d+1, 2*d-1, 2*d, 9*d, 10*d}):
            denominator = model.NewIntVar(1, d, context.new_name("d"))
            model.Add(denominator == d)
            a = base.ceil_ratio(context, n, denominator, 10, denominator_max=d)
            b = _ceil_product(context, n, denominator, 10, denominator_max=d)
            c = _ceil_linear(context, n, d, 10)
            expected.append((a, b, c, ceil(n, d)))
            count += 1
    assert not model.Validate(), model.Validate()
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 0.5
    status = solver.Solve(model)
    assert status == cp_model.OPTIMAL, solver.StatusName(status)
    for a, b, c, value in expected:
        assert solver.Value(a) == solver.Value(b) == solver.Value(c) == value
    # Also check all possibilities of small *variable* numerators/denominators,
    # independently enumerating admissibility through Python's exact arithmetic.
    algebra = 0
    for d, n, q in product(range(1, 21), range(-20, 201), range(11)):
        before = 0 <= n+d-1 <= 11*20-1 and (n+d-1)//d == q
        after = q*d >= n and q*d <= n+d-1
        assert before == after
        algebra += 1
    # Ask CP-SAT for any disagreement with *unfixed* n and d. Infeasibility is
    # the expected result. This is distinct from evaluating fixed test rows.
    counterexample = cp_model.CpModel()
    c = Context(counterexample)
    n = counterexample.NewIntVar(-10, 100, "numerator")
    d = counterexample.NewIntVar(1, 10, "denominator")
    native = base.ceil_ratio(c, n, d, 10, denominator_max=10)
    reformulated = _ceil_product(c, n, d, 10, denominator_max=10)
    counterexample.Add(native != reformulated)
    solver.parameters.max_time_in_seconds = 0.5
    status = solver.Solve(counterexample)
    assert status == cp_model.INFEASIBLE, solver.StatusName(status)
    invalid = 0
    for d in (1, 3, 10):
        for n in (-d, 10*d+1):
            for mode in ("native", "linear", "product"):
                m = cp_model.CpModel()
                c = Context(m)
                if mode == "native":
                    base.ceil_ratio(c, n, d, 10)
                elif mode == "linear":
                    _ceil_linear(c, n, d, 10)
                else:
                    _ceil_product(c, n, m.NewConstant(d), 10, denominator_max=d)
                assert solver.Solve(m) == cp_model.INFEASIBLE
                invalid += 1
    return {"cp_cases": count, "integer_equivalence_cases": algebra,
            "unfixed_counterexample_search": "INFEASIBLE",
            "out_of_domain_cp_cases": invalid}


def degenerate_guard_checks():
    # Original unchosen groups may exceed PENALTY_MAX when a present side is
    # zero units. The install-time guard must keep that original restriction.
    from fpg_core.floor_plan_solver.preparation import CoordinateScale
    assert CoordinateScale(1).minimum_length(1e-12) == 0
    results = {}
    old_groups = shared._shared_wall_groups
    try:
        for variant in ("baseline", "shared_wall_grouped", "shared_wall_axis_best"):
            model = cp_model.CpModel()
            context = Context(model)
            prepared = SimpleNamespace(id_key="degenerate", min_width=0, min_length=0)
            context.problem.rooms = (prepared,)
            room = SimpleNamespace(
                room=prepared, width=model.NewConstant(0), length=model.NewConstant(1),
                present=model.NewConstant(1),
            )
            rows = [(room, tuple(model.NewConstant(x) for x in (0, 0, 0, 1)), {
                "minimum_shared_sides": 2, "arrangement": "adjacent",
                "uncovered_length_tolerance": 0,
            })]
            shared._shared_wall_groups = lambda *_: iter(rows)
            restore = (lambda: None) if variant == "baseline" else install(variant)
            try:
                shared.SoftFullySharedWallConstraint().build_penalty(context, {})
            finally:
                restore()
            solver = cp_model.CpSolver()
            solver.parameters.num_search_workers = 1
            status = solver.Solve(model)
            assert status == cp_model.INFEASIBLE, (variant, solver.StatusName(status))
            results[variant] = solver.StatusName(status)
    finally:
        shared._shared_wall_groups = old_groups
    return results


if __name__ == "__main__":
    result = {
        "shared_wall_integer_algebra_cases": algebra_checks(),
        "shared_wall_original_vs_candidate_cp_cases": encoding_checks(),
        "ceil": ceil_checks(),
        "degenerate_domain_guard": degenerate_guard_checks(),
        "status": "passed",
        "scope": "Arithmetic and isolated encodings; not end-to-end performance evidence.",
    }
    destination = Path(__file__).with_name("soft_equivalence_results.json")
    destination.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
