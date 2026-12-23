"""Small bounded correctness checks for the isolated hard-model candidates."""
from __future__ import annotations
import json
import os
import random
from pathlib import Path
from types import SimpleNamespace
from time import perf_counter

# Stay off the parent's timed-solve CPUs; this is only a correctness probe.
if hasattr(os, 'sched_getaffinity'):
    available = sorted(os.sched_getaffinity(0))
    if len(available) > 2:
        os.sched_setaffinity(0, available[2:3])

from ortools.sat.python import cp_model
import hard_candidates as candidate
from fpg_core.floor_plan_solver.constraints.room_specific import h_attached_bathroom_pairing as pairing
from fpg_lab.experiments.m_series.ma1 import constraints as ma1

class Context:
    def __init__(self, model):
        self.model = model
        self._n = 0
        self.adjacency_cache = {}
    def new_name(self, prefix, *parts):
        self._n += 1
        return f'{prefix}_{self._n}'


def room(context, key):
    m = context.model
    present = m.NewBoolVar(key + '_present')
    x = m.NewIntVar(0, 5, key + '_x')
    y = m.NewIntVar(0, 5, key + '_y')
    w = m.NewIntVar(0, 3, key + '_w')
    h = m.NewIntVar(0, 3, key + '_h')
    xe = m.NewIntVar(0, 8, key + '_xe')
    ye = m.NewIntVar(0, 8, key + '_ye')
    m.Add(xe == x + w)
    m.Add(ye == y + h)
    m.Add(w >= 1).OnlyEnforceIf(present)
    m.Add(h >= 1).OnlyEnforceIf(present)
    for v in (x,y,w,h):
        m.Add(v == 0).OnlyEnforceIf(present.Not())
    return SimpleNamespace(room=SimpleNamespace(id_key=key), present=present,
                           x=x,y=y,width=w,length=h,x_end=xe,y_end=ye)


def main():
    started = perf_counter()
    checks = []
    # Exhaustive finite truth-table comparison independent of CP-SAT helpers.
    for radius in (1, 2, 3, 7, 10, 40):
        facets = candidate.disk_facets(radius)
        count = 0
        for x in range(-radius-2, radius+3):
            for y in range(-radius-2, radius+3):
                expected = x*x+y*y <= radius*radius
                actual = all(a*x+b*y <= c for a,b,c in facets)
                assert actual == expected, (radius,x,y)
                count += 1
        checks.append({'check':'integer_disk_exhaustive','radius':radius,
                       'points':count,'facets':len(facets),'result':'PASS'})
    # Higher scale: every integer x has its boundary point checked inside/outside;
    # random interior/exterior samples include all quadrants.
    radius = 400
    facets = candidate.disk_facets(radius)
    from math import isqrt
    points = []
    for x in range(-radius,radius+1):
        ymax = isqrt(radius*radius-x*x)
        for sign in (-1,1):
            points += [(x,sign*ymax),(x,sign*(ymax+1))]
    rng = random.Random(19)
    points += [(rng.randint(-405,405),rng.randint(-405,405)) for _ in range(2000)]
    for x,y in points:
        assert all(a*x+b*y<=c for a,b,c in facets) == (x*x+y*y<=radius*radius)
    checks.append({'check':'integer_disk_boundary_and_random','radius':radius,
                   'points':len(points),'facets':len(facets),'result':'PASS'})
    # Prove no geometry in the finite test domain makes old/new exact adjacency
    # disagree. Required/optional/absent rooms and short spans are represented.
    for minimum in (1, 2, 3):
        model = cp_model.CpModel()
        context = Context(model)
        first, second = room(context, 'a'), room(context, 'b')
        old = pairing._exact_shared_wall_literal(context, first, second, minimum)
        new = candidate.exact_shared_wall_compact(context, first, second, minimum)
        model.Add(old != new)
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.max_time_in_seconds = 2
        status = solver.Solve(model)
        assert status == cp_model.INFEASIBLE, solver.StatusName(status)
        checks.append({'check':'pairing_no_counterexample','minimum_overlap':minimum,
                       'wall_seconds':solver.WallTime(),'status':solver.StatusName(status)})
    # The complete old/new route helper on pinned non-overlapping contact
    # geometry, with required and disabled route witnesses. Boundary examples
    # exercise 40-unit circular rather than Manhattan/Chebyshev distance.
    route_results = []
    for x in (10, 20, 40, 48, 49, 50, 51, 60):
        for y in (0, 30):
            for force in (0, 1):
                statuses = []
                for function in (ma1._near_via_hall, candidate.near_via_hall_hull):
                    model = cp_model.CpModel()
                    context = Context(model)
                    context.problem = SimpleNamespace(
                        floor=SimpleNamespace(width=100, length=80),
                        scale=SimpleNamespace(maximum_length=lambda value:int(value)))
                    def pinned(name, x, y, width, length):
                        def fixed(label, value):
                            return model.NewIntVar(value,value,name+label)
                        return SimpleNamespace(room=SimpleNamespace(id_key=name),
                            present=fixed('present',1),x=fixed('x',x),y=fixed('y',y),
                            width=fixed('w',width),length=fixed('h',length),
                            x_end=fixed('xe',x+width),y_end=fixed('ye',y+length))
                    kitchen=pinned('k',0,0,10,20)
                    dining=pinned('d',x,y,10,20)
                    hall=pinned('h',0,20,80,10)
                    via=function(context,kitchen,dining,hall,10)
                    model.Add(via == force)
                    solver=cp_model.CpSolver()
                    solver.parameters.num_search_workers=1
                    solver.parameters.max_time_in_seconds=.2
                    status=solver.Solve(model)
                    assert status in (cp_model.OPTIMAL,cp_model.INFEASIBLE)
                    statuses.append(solver.StatusName(status))
                assert statuses[0] == statuses[1], (x,y,force,statuses)
                route_results.append({'x':x,'y':y,'via':force,'status':statuses[0]})
    checks.append({'check':'complete_route_helpers_pinned_geometry',
                   'cases':len(route_results),'result':'PASS','details':route_results})
    # Exact shape-table enumeration against the unchanged structural predicate.
    shape_cases = 0
    for minimum_width in (1,2,3):
        for minimum_length in (1,2,3):
            for minimum_area, maximum_area in ((0,64),(5,12),(11,11),(17,25),(33,39)):
                for maximum_short in (2,4,8):
                    for axis in ('x','y','any'):
                        for optional in (False,True):
                            rows = candidate.area_tuples(minimum_width,8,minimum_length,8,
                                minimum_area,maximum_area,maximum_short,axis,optional)
                            expected = {(0,0,0)} if optional else set()
                            for w in range(minimum_width,9):
                                for h in range(minimum_length,9):
                                    short_ok = ((w<=maximum_short) if axis=='x' else
                                                (h<=maximum_short) if axis=='y' else
                                                (w<=maximum_short or h<=maximum_short))
                                    if minimum_area<=w*h<=maximum_area and short_ok:
                                        expected.add((w,h,w*h))
                            assert rows is not None
                            assert set(rows)==expected
                            shape_cases += 1
    checks.append({'check':'exact_area_table_bruteforce','input_cases':shape_cases,'result':'PASS'})
    # Zero-minimum legacy structural domains fall back rather than divide by zero.
    assert candidate.area_tuples(0,8,0,8,0,64,4,'any',False) is None
    checks.append({'check':'area_table_degenerate_domain_fallback','result':'PASS'})
    # Compare actual original and candidate CP-SAT structural models, not only
    # the tuple generator, over every projected dimension/area solution.
    from fpg_core.domain import RoomId, RoomType, RoomWidthAxis
    from fpg_core.floor_plan_solver.model import _create_room_variables
    from fpg_core.floor_plan_solver.preparation import PreparedFloor, PreparedRoom
    structural_cases = 0
    for axis in RoomWidthAxis:
        for optional in (False,True):
            for minimum_area,maximum_area in ((4,20),(11,11),(16,24)):
                problem=SimpleNamespace(floor=PreparedFloor(7,8))
                prepared=PreparedRoom(RoomId('shape'),'shape','shape',RoomType.BEDROOM,
                    'Shape',2,7,2,8,3,axis,minimum_area,maximum_area)
                projections=[]
                for build in (_create_room_variables,candidate.create_room_variables_table):
                    model=cp_model.CpModel()
                    variables=build(model,problem,prepared,optional)
                    model.Add(variables.x==0)
                    model.Add(variables.y==0)
                    found=set()
                    class Collect(cp_model.CpSolverSolutionCallback):
                        def on_solution_callback(self):
                            found.add(tuple(self.Value(v) for v in
                                (variables.present,variables.width,variables.length,variables.area)))
                    solver=cp_model.CpSolver()
                    solver.parameters.num_search_workers=1
                    solver.parameters.enumerate_all_solutions=True
                    solver.parameters.max_time_in_seconds=.5
                    status=solver.Solve(model,Collect())
                    assert status in (cp_model.OPTIMAL,cp_model.INFEASIBLE),solver.StatusName(status)
                    projections.append(found)
                assert projections[0]==projections[1],(axis,optional,minimum_area)
                structural_cases+=1
    checks.append({'check':'complete_structural_model_solution_projection',
                   'input_cases':structural_cases,'result':'PASS'})
    report = {'checks':checks,'elapsed_seconds':perf_counter()-started}
    output = Path(__file__).with_name('hard_verification.json')
    output.write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))

if __name__ == '__main__':
    main()
