"""Independent adversarial checks; candidate modules are read-only inputs."""
from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
from types import SimpleNamespace

if hasattr(os, "sched_getaffinity"):
    available = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, available[2:3] or available[-1:])

from ortools.sat.python import cp_model
from fpg_core.floor_plan_solver.constraints import h_fully_shared_wall as original
from soft_candidates import grouped_shared_wall_penalty, axis_best_shared_wall_penalty, install
from hard_candidates import disk_facets


class Context:
    def __init__(self, model):
        self.model = model
        self.problem = SimpleNamespace(floor=SimpleNamespace(width=5, length=6), scale=SimpleNamespace(factor=10))
        self.counter = 0

    def new_name(self, *parts):
        self.counter += 1
        return f"v{self.counter}"


def native_checks():
    results = []
    for sides, arrangement, tolerance in ((1, "any", 0), (2, "any", 0), (2, "adjacent", 0.21), (3, "adjacent", 0), (4, "adjacent", 20)):
        model = cp_model.CpModel()
        context = Context(model)
        present = model.NewBoolVar("present")
        width = model.NewIntVar(0, 3, "width")
        height = model.NewIntVar(0, 4, "height")
        model.Add(width == 3).OnlyEnforceIf(present)
        model.Add(height == 4).OnlyEnforceIf(present)
        model.Add(width == 0).OnlyEnforceIf(present.Not())
        model.Add(height == 0).OnlyEnforceIf(present.Not())
        contact = tuple(model.NewIntVar(0, bound, f"c{i}") for i, bound in enumerate((3, 4, 3, 4)))
        for i, value in enumerate(contact):
            model.Add(value <= (width if i % 2 == 0 else height))
        room = SimpleNamespace(room=SimpleNamespace(id_key="same_room"), present=present, width=width, length=height)
        rule = {"minimum_shared_sides": sides, "arrangement": arrangement, "uncovered_length_tolerance": tolerance}
        # Distinct simultaneously applicable rules share contacts but retain
        # separate penalties and denominator entries, including absences.
        other_rule = {"minimum_shared_sides": 2, "arrangement": "adjacent", "uncovered_length_tolerance": 0.11}
        rows = [(room, contact, rule), (room, contact, other_rule)]
        old_groups = original._shared_wall_groups
        original._shared_wall_groups = lambda *_: iter(rows)
        try:
            reference = original.SoftFullySharedWallConstraint().build_penalty(context, {})
            grouped = grouped_shared_wall_penalty(None, context, {})
            axis = axis_best_shared_wall_penalty(None, context, {})
        finally:
            original._shared_wall_groups = old_groups
        a, b = model.NewBoolVar("different_grouped"), model.NewBoolVar("different_axis")
        model.Add(reference != grouped).OnlyEnforceIf(a)
        model.Add(reference != axis).OnlyEnforceIf(b)
        model.AddBoolOr([a, b])
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.max_time_in_seconds = 2
        status = solver.Solve(model)
        results.append({"sides": sides, "arrangement": arrangement, "tolerance": tolerance,
                        "status": solver.StatusName(status), "seconds": solver.WallTime()})
        if status not in (cp_model.INFEASIBLE, cp_model.UNKNOWN):
            raise AssertionError(results[-1])
    return results


def independent_arithmetic():
    count = 0
    for width, height in itertools.product(range(1, 5), repeat=2):
        for contacts in itertools.product(range(width+1), range(height+1), range(width+1), range(height+1)):
            lengths = (width, height, width, height)
            for needed, adjacent in ((1, False), (2, False), (2, True), (3, True), (4, True)):
                for allowance in (0, 1, 3, 100):
                    values = []
                    ratios = {}
                    for group in itertools.combinations(range(4), needed):
                        if needed == 2 and adjacent and group[1]-group[0] == 2:
                            continue
                        total = sum(lengths[i] for i in group)
                        excess = max(total-sum(contacts[i] for i in group)-allowance,
                                     sum(contacts[i] == 0 for i in group), 0)
                        assert 0 <= excess <= total
                        values.append((10000*excess+total-1)//total)
                        key = (sum(i % 2 == 0 for i in group), sum(i % 2 == 1 for i in group))
                        ratios.setdefault(key, []).append(excess)
                    axis_values = []
                    for (nx, ny), excesses in ratios.items():
                        chosen = sorted((contacts[0], contacts[2]), reverse=True)[:nx] + sorted((contacts[1], contacts[3]), reverse=True)[:ny]
                        total = nx*width+ny*height
                        numerator = max(total-sum(chosen)-allowance, chosen.count(0), 0)
                        assert numerator == min(excesses)
                        axis_values.append((10000*numerator+total-1)//total)
                    assert min(values) == min(axis_values)
                    count += 1
    return count


def disk_checks():
    count = 0
    for radius in (0, 1, 2, 3, 7, 13, 40, 63):
        facets = disk_facets(radius)
        for x, y in itertools.product(range(-radius-2, radius+3), repeat=2):
            old = x*x+y*y <= radius*radius
            new = all(a*x+b*y <= c for a, b, c in facets)
            assert old == new, (radius, x, y)
            count += 1
    return count


def degenerate_guard_checks():
    answers = {}
    for mode in ("original", "raw_grouped", "raw_axis", "shared_wall_grouped", "shared_wall_axis_best"):
        model = cp_model.CpModel()
        context = Context(model)
        context.problem.rooms = (SimpleNamespace(min_width=0, min_length=0),)
        room = SimpleNamespace(room=SimpleNamespace(id_key="zero_width"),
            present=model.NewConstant(1), width=model.NewConstant(0), length=model.NewConstant(1))
        contacts = tuple(model.NewConstant(v) for v in (0, 0, 0, 1))
        rule = {"minimum_shared_sides": 2, "arrangement": "adjacent", "uncovered_length_tolerance": 0}
        old_groups = original._shared_wall_groups
        original._shared_wall_groups = lambda *_: iter(((room, contacts, rule),))
        restore = lambda: None
        try:
            if mode == "raw_grouped":
                grouped_shared_wall_penalty(None, context, {})
            elif mode == "raw_axis":
                axis_best_shared_wall_penalty(None, context, {})
            else:
                if mode != "original":
                    restore = install(mode)
                original.SoftFullySharedWallConstraint().build_penalty(context, {})
        finally:
            restore()
            original._shared_wall_groups = old_groups
        solver = cp_model.CpSolver(); solver.parameters.num_search_workers = 1
        status = solver.Solve(model)
        expected = cp_model.OPTIMAL if mode.startswith("raw_") else cp_model.INFEASIBLE
        assert status == expected, (mode, solver.StatusName(status))
        answers[mode] = solver.StatusName(status)
    return answers


if __name__ == "__main__":
    result = {"independent_shared_wall_cases": independent_arithmetic(),
              "free_contact_counterexample_models": native_checks(),
              "integer_disk_points": disk_checks(), "degenerate_guard": degenerate_guard_checks()}
    Path(__file__).with_name("crossreview_objectives_results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
