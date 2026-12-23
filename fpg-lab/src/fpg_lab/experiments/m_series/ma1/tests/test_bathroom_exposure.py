import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from ortools.sat.python import cp_model
from fpg_core.domain import RoomType
from fpg_core.floor_plan_solver.constraints.exposure_rules import apply_rules
from fpg_core.floor_plan_solver.preparation import CoordinateScale

from fpg_lab.experiments.m_series.ma1.configuration import upgrade_profile


@pytest.mark.parametrize('kind', ['bathroom', 'attached_bathroom'])
@pytest.mark.parametrize(('shield_width', 'allowed'), [(0, False), (9, False), (10, True)])
def test_solver_and_evaluator_agree_on_recessed_front_exposure(kind, shield_width, allowed):
    from dataclasses import replace
    from fpg_core.domain import (ExecutionMode, FloorPlan, FloorPlanGenerationSpec, FloorPlanRoom,
                                 FloorSpec, Point, Polygon, RoomId, RoomSizeSpec, RoomSpec)
    from fpg_core.floor_plan_scoring import (CRITICAL_GROUP, ENCLOSED_VOIDS_KEY,
        EXTERIOR_EXPOSURE_COMPLIANCE_KEY, GEOMETRY_INTEGRITY_KEY, ROOM_PLACEMENT_QUALITY_KEY, FUNCTIONAL_GROUP, EvaluatorRule,
        ExteriorExposureComplianceSettings, RoomPlacementQualitySettings, FloorPlanScoringInput, create_default_config,
        score_floor_plan)

    default = json.loads((Path(__file__).parents[1] / 'configuration.default.json').read_text(encoding='utf-8'))
    stage = default['floor_plan_solver']['initial']
    rules = next(x for x in stage['hard_constraints'] if x['key'] == 'exterior_wall_exposure')['settings']['rules']
    rule = next(r for r in rules if r['id'] == 'bathroom_no_front_exposure')
    rule['room_types'] = [RoomType(t) for t in rule['room_types']]
    boxes = [('bath', kind, (10, 10, 10, 10)), ('other', 'living_room', (0, 0, 10, 20))]
    if shield_width:
        boxes.append(('shield', 'dining_room', (10, 0, shield_width, 10)))
    model = cp_model.CpModel()
    counter = iter(range(100000))
    rooms = {}
    plan_rooms = []
    for name, room_type, (x, y, width, length) in boxes:
        present = model.NewBoolVar(name)
        model.Add(present == 1)
        room_type = RoomType(room_type)
        rooms[name] = SimpleNamespace(room=SimpleNamespace(id_key=name, room_type=room_type), present=present,
                                      x=x, y=y, x_end=x+width, y_end=y+length)
        polygon = Polygon(tuple(Point(a, b) for a, b in ((x, y), (x+width, y), (x+width, y+length), (x, y+length))))
        plan_rooms.append(FloorPlanRoom(RoomId(name), room_type, name, polygon))
    ctx = SimpleNamespace(model=model, room_variables=rooms, require=lambda constraint: constraint,
                          exposure_cache={}, exposure_blocker_cache={},
                          problem=SimpleNamespace(scale=CoordinateScale(1), floor=SimpleNamespace(width=50, length=50)),
                          new_name=lambda *args: str(next(counter)))
    apply_rules(ctx, {'rules': [rule]}, 'exterior_wall_exposure')
    assert (cp_model.CpSolver().Solve(model) == cp_model.OPTIMAL) == allowed

    boundary = Polygon(tuple(Point(x, y) for x, y in ((0, 0), (50, 0), (50, 50), (0, 50))))
    plan = FloorPlan(boundary, plan_rooms)
    spec = FloorPlanGenerationSpec(FloorSpec(50, 50), tuple(
        RoomSpec(r.id, r.room_type, r.name, RoomSizeSpec(1, 50, 1, 2500)) for r in plan_rooms), ())
    config = create_default_config()
    config = replace(config, critical_gates_only=True, evaluators=(
        *(r for r in config.evaluators if r.key in (GEOMETRY_INTEGRITY_KEY, ENCLOSED_VOIDS_KEY)),
        EvaluatorRule(EXTERIOR_EXPOSURE_COMPLIANCE_KEY, CRITICAL_GROUP,
                      ExteriorExposureComplianceSettings(), minimum_score=100),
        EvaluatorRule(ROOM_PLACEMENT_QUALITY_KEY, FUNCTIONAL_GROUP, RoomPlacementQualitySettings()),))
    result = score_floor_plan(FloorPlanScoringInput(plan, spec, config), mode=ExecutionMode.DEBUG)
    row = next(r for r in result.details.evaluator_results if r.evaluator_key == EXTERIOR_EXPOSURE_COMPLIANCE_KEY)
    check = next(c for c in row.visualization_payload['checks'] if c['id'] == 'bathroom_front_exposure')
    assert check['passed'] == allowed


@pytest.mark.parametrize('kind', ['bathroom', 'attached_bathroom', 'bedroom', 'kitchen'])
def test_each_room_needs_a_fully_exposed_wall(kind):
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
        for exposure in ('full', 'partial', 'blocked'):
            model = cp_model.CpModel()
            counter = iter(range(100000))
            rooms = {}
            boxes = [('a', kind, (5, 5, 10, 10)), ('b', kind, (30, 30, 5, 5))]
            if exposure != 'full':
                boxes += [
                    ('front', 'bedroom', (5, 0, 10 if exposure == 'blocked' else 9, 2)),
                    ('back', 'bedroom', (5, 18, 10, 2)),
                    ('left', 'bedroom', (0, 5, 2, 10)),
                    ('right', 'bedroom', (18, 5, 2, 10)),
                ]
            for name, room_type, (x, y, width, length) in boxes:
                present = model.NewBoolVar(name)
                model.Add(present == 1)
                rooms[name] = SimpleNamespace(room=SimpleNamespace(id_key=name, room_type=RoomType(room_type)), present=present, x=x, y=y, x_end=x+width, y_end=y+length)
            ctx = SimpleNamespace(model=model, room_variables=rooms, require=lambda constraint: constraint, exposure_cache={}, exposure_blocker_cache={}, problem=SimpleNamespace(scale=CoordinateScale(1), floor=SimpleNamespace(width=50, length=50)), new_name=lambda *args: str(next(counter)))
            apply_rules(ctx, {'rules': [rule]}, 'exterior_wall_exposure')
            status = cp_model.CpSolver().Solve(model)
            assert status == (cp_model.OPTIMAL if exposure == 'full' else cp_model.INFEASIBLE)


@pytest.mark.parametrize('previous_partial_policy', [False, True])
def test_exposure_policy_upgrades_active_profiles_without_touching_other_stages(previous_partial_policy):
    from copy import deepcopy

    default = json.loads((Path(__file__).parents[1] / 'configuration.default.json').read_text(encoding='utf-8'))
    old = deepcopy(default)
    hard_ids = {
        'bathroom_exterior', 'attached_bathroom_exterior',
        'bedroom_exterior', 'kitchen_exterior', 'bathroom_no_front_exposure',
    }
    for stage in old['floor_plan_solver'].values():
        hard = next(x for x in stage['hard_constraints'] if x['key'] == 'exterior_wall_exposure')
        soft = next(x for x in stage['soft_constraints'] if x['key'] == 'exterior_wall_exposure')
        soft['weight'] = 7
        if previous_partial_policy:
            for rule in hard['settings']['rules']:
                if rule['id'] in hard_ids and rule['id'].endswith('_exterior'):
                    for leaf in rule['requirement']['any']:
                        leaf['coverage'] = 'any_segment'
                elif rule['id'] == 'bathroom_no_front_exposure':
                    rule['requirement']['coverage'] = 'not_full_wall'
            next(r for r in soft['settings']['rules']
                 if r['id'] == 'kitchen_no_front_exposure')['requirement']['coverage'] = 'no_exposure'
        else:
            hard['settings']['rules'] = [
                r for r in hard['settings']['rules'] if r['id'] not in hard_ids
            ]
            soft['settings']['rules'] = [
                r for r in soft['settings']['rules'] if r['id'] != 'kitchen_no_front_exposure'
            ]
    original = deepcopy(old)
    upgraded = upgrade_profile(old, default)
    assert old == original
    assert upgrade_profile(upgraded, default) == upgraded
    for stage in upgraded['floor_plan_solver'].values():
        hard = next(x for x in stage['hard_constraints'] if x['key'] == 'exterior_wall_exposure')
        rules = {r['id']: r for r in hard['settings']['rules']}
        assert hard_ids <= rules.keys()
        for kind in ('bathroom', 'attached_bathroom', 'bedroom', 'kitchen'):
            assert rules[kind + '_exterior']['match'] == {'policy': 'all'}
            assert all(r['coverage'] == 'full_wall'
                       for r in rules[kind + '_exterior']['requirement']['any'])
        bathroom = rules['bathroom_no_front_exposure']
        assert set(bathroom['room_types']) == {'bathroom', 'attached_bathroom'}
        assert bathroom['requirement'] == {'side': 'front', 'coverage': 'no_exposure'}
        soft = next(x for x in stage['soft_constraints'] if x['key'] == 'exterior_wall_exposure')
        assert soft['weight'] == 7
        soft_rules = {r['id']: r for r in soft['settings']['rules']}
        assert set(soft_rules) == {'kitchen_back_exposure', 'kitchen_no_front_exposure'}
        assert soft_rules['kitchen_no_front_exposure']['requirement'] == {
            'side': 'front', 'coverage': 'not_full_wall',
        }
    assert upgraded['floor_plan_scoring'] == old['floor_plan_scoring']
    assert upgraded['post_processing'] == old['post_processing']
