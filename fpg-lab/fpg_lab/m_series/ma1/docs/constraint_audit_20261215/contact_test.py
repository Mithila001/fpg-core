"""Native pointwise and free-geometry checks for shared contact reuse."""
from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
from types import SimpleNamespace

if hasattr(os, "sched_getaffinity"):
    cpus = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, cpus[2:3] or cpus[-1:])

from ortools.sat.python import cp_model
from fpg_core.domain import RoomType
from fpg_core.floor_plan_solver.constraints import h_fully_shared_wall as shared
from fpg_core.floor_plan_solver.constraints.room_specific import s_hallway_efficiency as efficiency
from contact_candidates import install


class Context:
    def __init__(self):
        self.model = cp_model.CpModel()
        self.problem = SimpleNamespace(floor=SimpleNamespace(width=5, length=6, area=30))
        self.room_variables = {}
        self.counter = 0

    def new_name(self, *parts):
        self.counter += 1
        return f"v{self.counter}"

    def fixed(self, index, rectangle):
        x, y, width, length, present, kind = rectangle
        model = self.model
        room = SimpleNamespace(room=SimpleNamespace(id_key=str(index), room_type=kind),
            present=model.NewConstant(present), x=model.NewConstant(x), y=model.NewConstant(y),
            width=model.NewConstant(width), length=model.NewConstant(length),
            x_end=model.NewConstant(x+width), y_end=model.NewConstant(y+length),
            area=model.NewConstant(width*length))
        self.room_variables[str(index)] = room
        return room


def independent_penalty(rectangles, multiplier):
    halls = [r for r in rectangles if r[5] is RoomType.HALLWAY]
    if not halls:
        return 0
    perimeter = sum(2*(r[2]+r[3]) for r in halls)
    if not perimeter:
        return None
    contact = 0
    for i, a in enumerate(rectangles):
        if a[5] is not RoomType.HALLWAY:
            continue
        ax, ay, aw, ah = a[:4]
        for j, b in enumerate(rectangles):
            if i == j:
                continue
            bx, by, bw, bh = b[:4]
            ox = max(0, min(ax+aw,bx+bw)-max(ax,bx))
            oy = max(0, min(ay+ah,by+bh)-max(ay,by))
            contact += oy * ((ax == bx+bw) + (ax+aw == bx))
            contact += ox * ((ay == by+bh) + (ay+ah == by))
    wall = (10000*(perimeter-contact)+perimeter-1)//perimeter
    if not multiplier:
        return wall
    area = sum(r[2]*r[3] for r in halls)
    area_penalty = (10000*area+29)//30
    return (wall+area_penalty*multiplier+multiplier)//(multiplier+1)


def score(rectangles, multiplier, candidate):
    context = Context()
    for i, rectangle in enumerate(rectangles):
        context.fixed(i, rectangle)
    restore = install() if candidate else lambda: None
    try:
        value = efficiency.HallwayEfficiencyConstraint().build_penalty(context, {"area_penalty_multiplier": multiplier})
    finally:
        restore()
    solver = cp_model.CpSolver(); solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 0.3
    status = solver.Solve(context.model)
    assert status in (cp_model.OPTIMAL, cp_model.INFEASIBLE), solver.StatusName(status)
    return None if status == cp_model.INFEASIBLE else (value if isinstance(value, int) else solver.Value(value))


def free_geometry():
    results = []
    for multiplier in (0, 1, 3):
        context = Context()
        m = context.model
        x_intervals, y_intervals = [], []
        for i, (w, h, kind, optional) in enumerate(((1, 3, RoomType.HALLWAY, False), (2, 1, RoomType.HALLWAY, True), (2, 2, RoomType.BATHROOM, False))):
            present = m.NewBoolVar(f"p{i}")
            if not optional:
                m.Add(present == 1)
            x, y = m.NewIntVar(0, 5-w, f"x{i}"), m.NewIntVar(0, 6-h, f"y{i}")
            width, length = m.NewIntVar(0, w, f"w{i}"), m.NewIntVar(0, h, f"h{i}")
            m.Add(width == w*present); m.Add(length == h*present)
            m.Add(x == 0).OnlyEnforceIf(present.Not()); m.Add(y == 0).OnlyEnforceIf(present.Not())
            xe, ye = m.NewIntVar(0,5,f"xe{i}"), m.NewIntVar(0,6,f"ye{i}")
            m.Add(xe == x+width); m.Add(ye == y+length)
            area = m.NewIntVar(0,w*h,f"a{i}"); m.Add(area == w*h*present)
            xi = m.NewOptionalIntervalVar(x,width,xe,present,f"xi{i}")
            yi = m.NewOptionalIntervalVar(y,length,ye,present,f"yi{i}")
            x_intervals.append(xi); y_intervals.append(yi)
            context.room_variables[str(i)] = SimpleNamespace(room=SimpleNamespace(id_key=str(i),room_type=kind),
                present=present,x=x,y=y,width=width,length=length,x_end=xe,y_end=ye,area=area)
        m.AddNoOverlap2D(x_intervals,y_intervals)
        settings = {"area_penalty_multiplier": multiplier}
        before = efficiency.HallwayEfficiencyConstraint().build_penalty(context, settings)
        restore = install()
        try:
            after = efficiency.HallwayEfficiencyConstraint().build_penalty(context, settings)
        finally:
            restore()
        m.Add(before != after)
        solver = cp_model.CpSolver(); solver.parameters.num_search_workers = 1
        solver.parameters.max_time_in_seconds = 2
        status = solver.Solve(m)
        assert status == cp_model.INFEASIBLE, solver.StatusName(status)
        results.append({"area_multiplier": multiplier, "status": solver.StatusName(status)})
    return results


def cache_check():
    context = Context()
    context.fixed(0,(0,0,1,3,1,RoomType.HALLWAY))
    context.fixed(1,(1,0,2,2,1,RoomType.BATHROOM))
    restore = install()
    try:
        efficiency.HallwayEfficiencyConstraint().build_penalty(context,{})
        before = len(context.model._ma1_audit_contact_cache)
        settings = {"rules": [{"room_types": [RoomType.HALLWAY,RoomType.BATHROOM],
                               "minimum_shared_sides": 2,"arrangement":"adjacent"}]}
        list(shared._shared_wall_groups(context,settings))
        after = len(context.model._ma1_audit_contact_cache)
        assert before == after == 4, (before,after)
    finally:
        restore()
    return {"after_hallway_efficiency": before, "after_shared_wall_reuse": after}


if __name__ == "__main__":
    geometries = []
    for ax,ay,bx,by in itertools.product(range(4),range(4),range(3),range(4)):
        a=(ax,ay,1,2,1,RoomType.HALLWAY); b=(bx,by,2,2,1,RoomType.BATHROOM)
        if ax < bx+2 and bx < ax+1 and ay < by+2 and by < ay+2:
            continue
        geometries.append((a,b))
    geometries.extend([
        ((0,0,1,3,1,RoomType.HALLWAY),(1,0,2,1,1,RoomType.HALLWAY),(1,1,2,2,1,RoomType.BATHROOM)),
        ((0,0,1,3,1,RoomType.HALLWAY),(0,0,0,0,0,RoomType.HALLWAY),(1,0,2,2,1,RoomType.BATHROOM)),
        ((0,0,0,0,0,RoomType.HALLWAY),(1,0,2,2,1,RoomType.BATHROOM)),
        ((1,0,2,2,1,RoomType.BATHROOM),),
    ])
    cases = 0
    for rectangles,multiplier in itertools.product(geometries,(0,1,3)):
        expected=independent_penalty(rectangles,multiplier)
        before,after=score(rectangles,multiplier,False),score(rectangles,multiplier,True)
        assert before == after == expected, (rectangles,multiplier,before,after,expected)
        cases += 1
    result={"fixed_geometry_penalty_cases":cases,"original_candidate_solves":2*cases,
            "free_geometry_mismatch_models":free_geometry(),"cache_reuse":cache_check(),"result":"PASS"}
    Path(__file__).with_name("contact_test_results.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result))
