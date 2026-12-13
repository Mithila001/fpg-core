import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from ortools.sat.python import cp_model
from fpg_core.domain import RoomType
from fpg_core.floor_plan_solver.constraints.exposure_rules import apply_rules
from fpg_core.floor_plan_solver.preparation import CoordinateScale

from fpg_lab.m_series.ma1.configuration import upgrade_profile


@pytest.mark.parametrize('kind', ['bathroom', 'attached_bathroom'])
def test_each_bathroom_needs_a_clear_wall(kind):
    default = json.loads((Path(__file__).parents[1] / 'configuration.default.json').read_text(encoding='utf-8'))
    old = json.loads(json.dumps(default))
    for stage in old['floor_plan_solver'].values():
        use = next(x for x in stage['hard_constraints'] if x['key'] == 'exterior_wall_exposure')
        use['settings']['rules'] = [r for r in use['settings']['rules'] if not r['id'].endswith('_exterior')]
    upgraded = upgrade_profile(old, default)
    for stage in upgraded['floor_plan_solver'].values():
        rules = next(x for x in stage['hard_constraints'] if x['key'] == 'exterior_wall_exposure')['settings']['rules']
        rule = next(r for r in rules if r['id'] == kind + '_exterior')
        rule['room_types'] = [RoomType(kind)]
        for blocked in (False, True):
            model = cp_model.CpModel()
            counter = iter(range(100000))
            rooms = {}
            boxes = [('a', kind, (5, 5, 10, 10)), ('b', kind, (30, 30, 5, 5))]
            if blocked:
                boxes += [('front', 'bedroom', (5, 0, 10, 2)), ('back', 'bedroom', (5, 18, 10, 2)), ('left', 'bedroom', (0, 5, 2, 10)), ('right', 'bedroom', (18, 5, 2, 10))]
            for name, room_type, (x, y, width, length) in boxes:
                present = model.NewBoolVar(name)
                model.Add(present == 1)
                rooms[name] = SimpleNamespace(room=SimpleNamespace(id_key=name, room_type=RoomType(room_type)), present=present, x=x, y=y, x_end=x+width, y_end=y+length)
            ctx = SimpleNamespace(model=model, room_variables=rooms, require=lambda constraint: constraint, exposure_cache={}, exposure_blocker_cache={}, problem=SimpleNamespace(scale=CoordinateScale(1), floor=SimpleNamespace(width=50, length=50)), new_name=lambda *args: str(next(counter)))
            apply_rules(ctx, {'rules': [rule]}, 'exterior_wall_exposure')
            status = cp_model.CpSolver().Solve(model)
            assert (status == cp_model.INFEASIBLE) == blocked
