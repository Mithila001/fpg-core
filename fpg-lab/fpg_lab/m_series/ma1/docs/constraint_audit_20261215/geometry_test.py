"""Bounded equivalence checks against original exposure rules and independent geometry."""
from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
from types import SimpleNamespace

from ortools.sat.python import cp_model
from fpg_core.floor_plan_solver.constraints import exposure_rules
from geometry_candidates import _comparison_cache, _hard_rules, _projection_factory, install


class Context:
    def __init__(self, rectangles, diagnostic=None):
        self.model = cp_model.CpModel()
        self._name_counter = 0
        self.problem = SimpleNamespace(floor=SimpleNamespace(width=8, length=8), scale=SimpleNamespace(minimum_length=lambda x: int(x)))
        self.exposure_cache = {}
        self.exposure_blocker_cache = {}
        self.room_variables = {}
        self._diagnostic_assumption = None
        if diagnostic is not None:
            self._diagnostic_assumption = self.model.NewBoolVar("assumption")
            self.model.Add(self._diagnostic_assumption == diagnostic)
        for index, (x, y, w, h, present) in enumerate(rectangles):
            value = lambda name, v: self.model.NewConstant(v)
            r = SimpleNamespace(room=SimpleNamespace(id_key=str(index), room_type="target" if index == 0 else "blocker"),
                x=value("x", x), y=value("y", y), x_end=value("xe", x+w), y_end=value("ye", y+h),
                width=value("w", w), length=value("h", h), present=self.model.NewConstant(present))
            self.room_variables[str(index)] = r

    def new_name(self, name, *parts):
        self._name_counter += 1
        return f"{name}_{self._name_counter}"

    def require(self, constraint):
        if self._diagnostic_assumption is not None:
            constraint.OnlyEnforceIf(self._diagnostic_assumption)
        return constraint


def exposed(rectangles, side, minimum):
    x, y, w, h, present = rectangles[0]
    if not present:
        return False
    start, end = (x, x+w) if side in ("front", "back") else (y, y+h)
    intervals = []
    for ox, oy, ow, oh, op in rectangles[1:]:
        outward = {"front": oy+oh <= y, "back": oy >= y+h, "left": ox+ow <= x, "right": ox >= x+w}[side]
        if op and outward:
            intervals.append((ox, ox+ow) if side in ("front", "back") else (oy, oy+oh))
    if minimum is None:
        return all(b <= start or a >= end for a, b in intervals)
    return any(all(b <= s or a >= s+minimum for a, b in intervals) for s in range(start, end-minimum+1))


def truth(node, rectangles):
    if "all" in node:
        return all(truth(c, rectangles) for c in node["all"])
    if "any" in node:
        return any(truth(c, rectangles) for c in node["any"])
    side, cov = node["side"], node["coverage"]
    if cov == "full_wall":
        return exposed(rectangles, side, None)
    if cov == "not_full_wall":
        return rectangles[0][4] and not exposed(rectangles, side, None)
    if cov == "no_exposure":
        return rectangles[0][4] and not exposed(rectangles, side, 1)
    if cov == "minimum_or_full_wall":
        length = rectangles[0][2 if side in ("front", "back") else 3]
        return exposed(rectangles, side, None if length <= node["minimum_length"] else node["minimum_length"])
    return exposed(rectangles, side, 1 if cov == "any_segment" else node["minimum_length"])


def solve_rule(rectangles, requirement, candidate, policy="all", diagnostic=None):
    context = Context(rectangles, diagnostic)
    settings = {"rules": [{"id": "test", "room_types": ["target"], "match": {"policy": policy, "count": 1}, "requirement": requirement}]}
    if candidate is None:
        exposure_rules.apply_rules(context, settings, "test")
    else:
        _hard_rules(context, settings, "test", all_positive=candidate)
    assert not context.model.Validate(), context.model.Validate()
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 0.3
    status = solver.Solve(context.model)
    assert status in (cp_model.OPTIMAL, cp_model.INFEASIBLE), solver.StatusName(status)
    return status == cp_model.OPTIMAL


def main():
    if hasattr(os, "sched_getaffinity"):
        cpus = sorted(os.sched_getaffinity(0))
        os.sched_setaffinity(0, cpus[2:3] or cpus[-1:])
    cases = 0
    # Rectangles include outward-but-not-touching blockers, holes between two
    # blockers, exact touching endpoints, out-of-range blockers and absences.
    geometries = []
    target = (2, 3, 4, 2, 1)
    for a, b, c, d, op in itertools.product((0, 2, 3, 5), (1, 2), (0, 4), (1, 2), (0, 1)):
        geometries.append((target, (a, 0, b, 1, 1), (c, 1, d, 1, op)))
    geometries.extend([
        (target, (2, 0, 4, 1, 1)),
        (target, (2, 2, 4, 1, 1)),
        (target, (2, 5, 4, 1, 1)),
        ((0, 0, 0, 0, 0), (2, 0, 4, 1, 1)),
    ])
    leaves = []
    for side in ("front", "back", "left", "right"):
        for cov in ("full_wall", "not_full_wall", "any_segment", "no_exposure", "minimum_continuous_length", "minimum_or_full_wall"):
            leaves.append({"side": side, "coverage": cov, "minimum_length": 2})
    # Exhaustive combinations for front gap geometry; cover other directions
    # and all AST operators on a smaller boundary set.
    for n, rectangles in enumerate(geometries):
        requirements = leaves[:6] if n < len(geometries)-4 else leaves + [{"any": leaves[::6]}, {"all": [leaves[0], leaves[7]]}]
        for node in requirements:
            expected = bool(not rectangles[0][4] or truth(node, rectangles))
            statuses = [solve_rule(rectangles, node, mode) for mode in (None, False, True)]
            assert statuses == [expected]*3, (rectangles, node, statuses, expected)
            cases += 1
    # Optional absence cannot satisfy an at-least rule, and inactive diagnostic
    # assumptions must not turn hard requirements into unconditional geometry.
    for rectangles in geometries[-4:]:
        for node in leaves:
            for diagnostic in (None, 0, 1):
                statuses = [solve_rule(rectangles, node, mode, "at_least", diagnostic) for mode in (None, False, True)]
                expected = True if diagnostic == 0 else bool(truth(node, rectangles))
                assert statuses == [expected]*3, (rectangles, node, diagnostic, statuses, expected)
                cases += 1
    # A free-variable model proves caching shares exact complements without
    # excluding any assignment, for affine expressions including offsets.
    cache_checks = 0
    for offset in range(-2, 3):
        m = cp_model.CpModel()
        context = SimpleNamespace(model=m, new_name=lambda *args: "cached")
        x = m.NewIntVar(-2, 2, "x")
        y = m.NewIntVar(-2, 2, "y")
        first = _comparison_cache(context, x+offset, y)
        repeated = _comparison_cache(context, x, y-offset)
        reverse = _comparison_cache(context, y+1, x+offset)
        assert first.Index() == repeated.Index()
        assert first.Not().Index() == reverse.Index()
        bad = m.NewBoolVar("bad")
        m.Add(x+offset > y).OnlyEnforceIf(bad)
        m.Add(x+offset <= y).OnlyEnforceIf(bad.Not())
        m.Add(first == bad)
        s = cp_model.CpSolver(); s.parameters.num_search_workers = 1
        assert s.Solve(m) == cp_model.INFEASIBLE
        cache_checks += 1
    from fpg_core.floor_plan_solver.constraints.h_fully_shared_wall import _projected_overlap
    from fpg_core.floor_plan_solver.constraints.room_specific import h_bathroom_hallway_shared_wall as bathroom
    projection_checks = 0
    for compact, cached in itertools.product((False, True), repeat=2):
        m = cp_model.CpModel()
        context = SimpleNamespace(model=m, new_name=lambda *args: "projection")
        a, b, c, d = [m.NewIntVar(0, 6, name) for name in ("a", "b", "c", "d")]
        m.Add(a <= b); m.Add(c <= d)
        original = _projected_overlap(context, a, b, c, d, 6)
        func = _projection_factory(compact=compact, cached=cached)
        candidate = func(context, a, b, c, d, 6)
        if cached:
            assert candidate.Index() == func(context, c, d, a, b, 6).Index()
        m.Add(original != candidate)
        s = cp_model.CpSolver(); s.parameters.num_search_workers = 1
        assert s.Solve(m) == cp_model.INFEASIBLE
        projection_checks += 1
    contact_checks = 0
    for mode in ("projection_cache", "projection_compact", "projection_compact_cached"):
        context = Context([])
        m = context.model
        rooms = []
        for i in range(2):
            x, y, xe, ye = [m.NewIntVar(0, 6, f"{i}_{k}") for k in ("x", "y", "xe", "ye")]
            m.Add(x <= xe); m.Add(y <= ye)
            rooms.append(SimpleNamespace(x=x, y=y, x_end=xe, y_end=ye, room=SimpleNamespace(id_key=str(i))))
        original = bathroom._shared_side_overlaps(context, *rooms)
        restore = install(mode)
        try:
            candidate = bathroom._shared_side_overlaps(context, *rooms)
        finally:
            restore()
        differences = []
        for side in original:
            diff = m.NewBoolVar(side)
            m.Add(original[side] != candidate[side]).OnlyEnforceIf(diff)
            differences.append(diff)
        m.AddBoolOr(differences)
        s = cp_model.CpSolver(); s.parameters.num_search_workers = 1
        assert s.Solve(m) == cp_model.INFEASIBLE
        contact_checks += 1
    capacity_pairs = 0
    rects = [(x, y, w, h) for x in range(3) for y in range(3)
             for w in range(1, 4-x) for h in range(1, 4-y)]
    for a, b in itertools.product(rects, repeat=2):
        x, y, w, h = a; ox, oy, ow, oh = b
        if x < ox+ow and ox < x+w and y < oy+oh and oy < y+h:
            continue
        for point in range(3):
            assert sum(r[3] for r in (a, b) if r[0] <= point < r[0]+r[2]) <= 3
            assert sum(r[2] for r in (a, b) if r[1] <= point < r[1]+r[3]) <= 3
        capacity_pairs += 1
    result = {"fixed_geometry_rule_cases": cases, "candidate_and_original_solves": 3*cases,
              "affine_cache_unsat_checks": cache_checks, "projection_unsat_checks": projection_checks,
              "all_side_contact_unsat_checks": contact_checks, "redundant_capacity_geometry_pairs": capacity_pairs,
              "result": "PASS"}
    Path(__file__).with_name("geometry_test_results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
