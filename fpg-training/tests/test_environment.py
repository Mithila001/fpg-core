import copy
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from fpg_training import environment
from fpg_training import experiments
from fpg_training.zone_hints import zone_hints
from gymnasium.utils.env_checker import check_env
from stable_baselines3.common.env_checker import check_env as check_sb3_env


@pytest.fixture
def setup_env(monkeypatch):
    rooms = [
        {"id": "room_a", "room_type": "bedroom", "size": {"min_width": 2, "max_width": 4, "min_area": 8, "max_area": 16}},
        {"id": "room_b", "room_type": "kitchen", "size": {"min_width": 3, "max_width": 5, "min_area": 9, "max_area": 20}},
        {"id": "hallway_1", "room_type": "hallway", "size": {"min_width": 1, "max_width": 2, "min_area": 2, "max_area": 100}},
    ]
    snapshot = {"input": {"specification": {"floor": {"width": 10, "length": 12}, "rooms": rooms}},
                "coverage": {"minimum_ratio": 0.8}, "hallway_selection": {"minimum": 1, "maximum": 3},
                "effective_solver": {"initial": {"hard_constraints": [{"key": "room_zoning", "settings": {"enabled": True}}]}},
                "initial_time_limit": 20}
    catalogue = {"room_ids": ["room_a", "room_b"], "profile": {},
                 "scenarios": [{"id": "10x12", "width": 10, "length": 12, "split": "train", "request": {}}],
                 "config": {"solver": {"hallway_mode": "solver", "hallway_min": 1, "hallway_max": 3,
                                       "initial_time_limit": 20, "zoning_enabled": True},
                            "scenario": {"solver_profile": "test"},
                            "reward": {"infeasible": -1, "feasible": 1, "critically_valid": 2,
                                       "quality_bonus_max": 0.9, "speed_bonus_max": 0.05}}}
    result = {"status": "completed", "attempts": [{"status": "feasible", "duration_ms": 1500,
              "details": {"first_feasible_seconds": 5.0}}], "evaluation_status": "completed",
              "evaluation": {"result": {"passed_critical": True, "total_score": 80}}}
    calls = []
    monkeypatch.setattr(environment, "prepare_generation", lambda *args, **kwargs: copy.deepcopy(snapshot))
    def execute(prepared, **kwargs):
        calls.append((prepared, kwargs))
        return copy.deepcopy(result)
    monkeypatch.setattr(environment, "execute_generation", execute)
    return environment.FloorPlanEnv(catalogue), snapshot, result, calls


def test_gym_contract_and_action_mapping(setup_env):
    env, snapshot, _, calls = setup_env
    obs, info = env.reset(seed=42)
    assert env.observation_space.contains(obs)
    assert info["scenario_id"] == "10x12"
    terminal, reward, terminated, truncated, details = env.step(np.array([-1, -1, 1, 1], dtype=np.float32))
    assert env.observation_space.contains(terminal)
    assert terminated and not truncated
    assert details["hints"] == {"room_a": (0.0, 0.0), "room_b": (10.0, 12.0)}
    assert len(calls) == 1 and calls[0][0] == snapshot
    assert reward == pytest.approx(2 + .9 * .8 + .05 * .75)
    with pytest.raises(RuntimeError):
        env.step(env.action_space.sample())


def test_v2_policy_and_random_share_effective_room_zones(setup_env, monkeypatch):
    _, _, _, calls = setup_env
    training = Path(__file__).resolve().parents[1]
    state = training.parent / "fpg-lab/fpg_lab/m_series/ma2/data/state.json"
    config, request, profile = experiments.load_inputs(training / "configs/v2.toml", state)
    request.update(floor_limits={"max_width": 126, "max_length": 125}, aspect_ratio=1)
    snapshot = experiments.prepare_generation(request, profile, **experiments.settings(config, 42))
    floor = snapshot["input"]["specification"]["floor"]
    row = dict(floor, id="floor", split="validation", request=request)
    catalogue = {"version": 2, "action_decoder_version": experiments.V2_ACTION_DECODER,
                 "config": config, "profile": profile, "scenarios": [row],
                 "normalization": experiments.catalogue_normalization([row]),
                 "room_ids": [room["id"] for room in request["rooms"]]}
    env = environment.FloorPlanEnv(catalogue, split="validation")
    monkeypatch.setattr(environment, "prepare_generation", lambda *a, **kw: snapshot)
    observation, _ = env.reset(seed=42)
    assert (observation.shape, env.action_space.shape) == ((48,), (20,))
    _, _, _, _, info = env.step(np.zeros(20))
    assert info["hints"] == calls[-1][1]["hint_points"] == zone_hints(snapshot, env.room_ids, [0] * 20)
    monkeypatch.setattr(experiments, "execute_generation", environment.execute_generation)
    result = experiments.run_case(catalogue, row, 42, "zone_random")
    assert result["hints"] == calls[-1][1]["hint_points"]
    assert experiments.valid_attempt(result, "validation", experiments.V2_ACTION_DECODER)
    assert result["hints"] == experiments.run_case(catalogue, row, 42, "zone_random")["hints"]

    types = {str(room["id"]): room["room_type"] for room in snapshot["input"]["specification"]["rooms"]}
    zoning = next(item["settings"] for item in snapshot["effective_solver"]["initial"]["hard_constraints"]
                  if item["key"] == "room_zoning")
    blocked = {rule["room_type"]: set(rule["prohibited"]) for rule in zoning["rules"]}
    cells = {room_id: Counter() for room_id in env.room_ids}
    for x in np.linspace(-1, 1, 37):
        for y in np.linspace(-1, 1, 73):
            points = zone_hints(snapshot, env.room_ids, [x, y] * 10)
            for room_id, (px, py) in points.items():
                assert 0 <= px <= floor["width"] and 0 <= py <= floor["length"]
                cell = min(2, int(3 * px / floor["width"])) + 3 * min(2, int(3 * py / floor["length"]))
                cells[room_id][cell] += 1
    for room_id, counts in cells.items():
        assert counts.keys() == set(range(9)) - blocked.get(types[room_id], set())
    dining = next(counts for room_id, counts in cells.items() if types[room_id] == "dining_room")
    assert max(dining.values()) / min(dining.values()) < 1.2


def test_reproducibility_and_input_validation(setup_env):
    env, _, _, calls = setup_env
    obs1, info1 = env.reset(seed=123)
    obs2, info2 = env.reset(seed=123)
    np.testing.assert_array_equal(obs1, obs2)
    assert info1 == info2
    for action in ([float('nan')] * 4, [2] * 4, [0]):
        with pytest.raises(ValueError):
            env.step(action)
    assert not calls
    _, selected = env.reset(seed=1, options={"scenario_id": "10x12", "solver_seed": 42})
    assert selected["solver_seed"] == 42
    with pytest.raises(ValueError, match="solver_seed"):
        env.reset(seed=1, options={"solver_seed": 2**31 - 1})


def test_outcomes_and_infrastructure_errors(setup_env):
    env, _, result, _ = setup_env
    def run():
        env.reset(seed=1)
        return env.step(np.zeros(4, dtype=np.float32))
    result["attempts"][0].update(status="unknown", details={"first_feasible_seconds": None})
    result.update(status="failed", error={"stage": "initial", "type": "RuntimeError", "message": "unknown: timeout"})
    assert run()[1] == -1
    result["attempts"][0].update(status="feasible", details={"first_feasible_seconds": 5.0})
    result.update(status="completed", error=None, evaluation_status="invalid", evaluation={"result": {"passed_critical": False}})
    assert run()[1] == 1
    result["opening_error"] = {"message": "broken"}
    with pytest.raises(RuntimeError, match="evaluation failed"):
        run()
    result["opening_error"] = None
    result["attempts"][0]["status"] = "model_invalid"
    with pytest.raises(RuntimeError, match="Solver execution failed"):
        run()


def test_missing_timing_and_mismatched_inventory_are_rejected(setup_env):
    env, snapshot, result, _ = setup_env
    result["attempts"][0]["details"]["first_feasible_seconds"] = None
    env.reset(seed=1)
    with pytest.raises(RuntimeError, match="first-feasible timing"):
        env.step(np.zeros(4, dtype=np.float32))
    snapshot["input"]["specification"]["rooms"][0]["id"] = "other"
    with pytest.raises(ValueError, match="room inventory"):
        env.reset(seed=1)


def test_v3_rewards_use_one_vote_per_applicable_critical_evaluator(setup_env):
    previous, _, result, _ = setup_env
    previous.catalogue["config"]["reward"]["critical_bonus_max"] = 0.5
    env = environment.FloorPlanEnv(previous.catalogue)
    evaluation = result["evaluation"]
    def run():
        env.reset(seed=42)
        return env.step(np.zeros(4, dtype=np.float32))

    valid_reward = run()[1]
    result["evaluation_status"] = "invalid"
    evaluation["result"]["passed_critical"] = False
    evaluation["details"] = {"evaluator_results": [
        dict(group_key="critical", evaluator_key="geometry_integrity", status="completed", passed_threshold=True),
        dict(group_key="critical", evaluator_key="voids", status="completed", passed_threshold=False,
             findings=[{}, {}, {}]),
        dict(group_key="critical", evaluator_key="exposure", status="not_applicable", passed_threshold=None),
        dict(group_key="functional", status="skipped", passed_threshold=None),
    ]}
    _, reward, _, _, info = run()
    assert reward == 1.25 < valid_reward
    assert info["critical_checks"] == {"geometry_integrity": True, "voids": False}
    assert info["reward_components"] == {"base": 1, "critical": .25, "quality": 0, "speed": 0}
    evaluation["details"]["evaluator_results"][0]["passed_threshold"] = False
    _, reward, _, _, info = run()
    assert reward == 1.0 and info["critical_checks"] == {"geometry_integrity": False}
    evaluation["details"]["evaluator_results"].append(evaluation["details"]["evaluator_results"][0])
    with pytest.raises(RuntimeError, match="Invalid critical evaluator result"):
        run()
    evaluation.pop("details")
    with pytest.raises(RuntimeError, match="missing a failed critical evaluator"):
        run()


def test_gym_and_sb3_checkers_with_mock_solver(setup_env):
    env, _, _, _ = setup_env
    check_env(env, skip_render_check=True)
    check_sb3_env(env, warn=True)
