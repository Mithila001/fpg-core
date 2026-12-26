"""Independent adversarial edge checks of another reviewer's geometry variants."""
from __future__ import annotations

import json
import os
from pathlib import Path

if hasattr(os, "sched_getaffinity"):
    cpus = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, cpus[2:3] or cpus[-1:])

from ortools.sat.python import cp_model
from fpg_core.floor_plan_solver.constraints import exposure_rules
from fpg_core.floor_plan_solver import HardConstraintUse
from fpg_core.floor_plan_solver.exceptions import InvalidProfileError
from fpg_core.domain import RoomType
from geometry_candidates import _hard_rules, _comparison_cache
from geometry_test import Context, truth


def check(rectangles, node, targets, policy, count, diagnostic, mode):
    context = Context(rectangles, diagnostic)
    for index, room in enumerate(context.room_variables.values()):
        room.room.room_type = "target" if index in targets else "blocker"
    match = {"policy": policy}
    if policy != "all":
        match["count"] = count
    settings = {"rules": [{"id": "review", "room_types": ["target"],
                            "match": match, "requirement": node}]}
    if mode is None:
        exposure_rules.apply_rules(context, settings, "exterior_wall_exposure")
    else:
        _hard_rules(context, settings, "exterior_wall_exposure", all_positive=mode)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 0.2
    status = solver.Solve(context.model)
    assert status in (cp_model.OPTIMAL, cp_model.INFEASIBLE), solver.StatusName(status)
    return status == cp_model.OPTIMAL


def main():
    nodes = [
        {"side": "front", "coverage": "minimum_continuous_length", "minimum_length": 2},
        {"side": "right", "coverage": "minimum_or_full_wall", "minimum_length": 8},
        {"side": "back", "coverage": "minimum_or_full_wall", "minimum_length": 3},
        {"all": [
            {"side": "front", "coverage": "no_exposure"},
            {"any": [
                {"side": "left", "coverage": "full_wall"},
                {"side": "right", "coverage": "minimum_continuous_length", "minimum_length": 1},
            ]},
        ]},
        {"any": [
            {"side": "front", "coverage": "not_full_wall"},
            {"all": [
                {"side": "back", "coverage": "any_segment"},
                {"side": "left", "coverage": "full_wall"},
            ]},
        ]},
    ]
    geometries = [
        ((2, 3, 3, 2, 1), (5, 3, 2, 2, 1), (0, 0, 8, 1, 1)),
        ((2, 3, 3, 2, 1), (5, 3, 2, 2, 1), (0, 0, 3, 1, 1)),
        ((2, 3, 3, 2, 1), (5, 3, 2, 2, 1), (3, 0, 0, 1, 1)),
        ((2, 3, 3, 2, 1), (0, 0, 0, 0, 0), (0, 0, 8, 1, 1)),
        ((0, 0, 0, 0, 0), (0, 0, 0, 0, 0), (0, 0, 8, 1, 1)),
    ]
    cases = 0
    for rectangles in geometries:
        for node in nodes:
            for targets in ((0, 1), ()):
                for policy, count in (("all", 0), ("at_least", 1), ("at_least", 2), ("at_least", 3)):
                    for diagnostic in (None, 0, 1):
                        statuses = [check(rectangles, node, targets, policy, count, diagnostic, mode)
                                    for mode in (None, False, True)]
                        qualified = [bool(truth(node, (rectangles[i],) + tuple(
                            r for j, r in enumerate(rectangles) if j != i
                        ))) for i in targets]
                        expected = (
                            all(not rectangles[i][4] or ok for i, ok in zip(targets, qualified))
                            if policy == "all" else sum(qualified) >= count
                        )
                        if diagnostic == 0:
                            expected = True
                        assert statuses == [expected] * 3, (rectangles, node, targets, policy, count, diagnostic, statuses, expected)
                        cases += 1
    # Affine cache keys must preserve non-unit coefficients, repeated variables,
    # offsets, and complemented predicates, not just x<=y.
    cache_cases = 0
    for a, b, offset in ((2, -3, 1), (-2, 3, -1), (4, 2, -3), (1, -1, 0)):
        m = cp_model.CpModel()
        from types import SimpleNamespace
        ctx = SimpleNamespace(model=m, new_name=lambda *args: "review_cache")
        x = m.NewIntVar(-3, 3, "x")
        y = m.NewIntVar(-3, 3, "y")
        expression = a*x + b*y + offset
        lit = _comparison_cache(ctx, expression, 0)
        repeated = _comparison_cache(ctx, a*x + b*y, -offset)
        inverse = _comparison_cache(ctx, -expression+1, 0)
        assert lit.Index() == repeated.Index()
        assert lit.Not().Index() == inverse.Index()
        bad = m.NewBoolVar("bad")
        m.Add(expression > 0).OnlyEnforceIf(bad)
        m.Add(expression <= 0).OnlyEnforceIf(bad.Not())
        m.Add(lit == bad)
        s = cp_model.CpSolver()
        s.parameters.num_search_workers = 1
        assert s.Solve(m) == cp_model.INFEASIBLE
        cache_cases += 1
    # The public configuration boundary still rejects malformed leaves before
    # either private implementation is called.
    validation_cases = 0
    for bad_length in (0, -1, True, float("nan"), float("inf")):
        node = {"side": "front", "coverage": "minimum_continuous_length",
                "minimum_length": bad_length}
        try:
            HardConstraintUse("exterior_wall_exposure", {"rules": [{
                "id": "bad", "room_types": (RoomType.KITCHEN,),
                "match": {"policy": "all"}, "requirement": node,
            }]})
        except InvalidProfileError:
            validation_cases += 1
        else:
            raise AssertionError("Malformed exposure settings were accepted")
    result = {"status": "passed", "multi_target_nested_diagnostic_cases": cases,
              "original_and_candidate_solves": cases * 3,
              "nonunit_affine_counterexample_checks": cache_cases,
              "invalid_public_setting_cases": validation_cases}
    Path(__file__).with_name("crossreview_geometry_test_results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
