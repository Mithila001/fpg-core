"""Single-step floor-plan hint environment using MA2 prepared snapshots."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import gymnasium as gym
import numpy as np
from fpg_lab.m_series.ma2 import execute_generation, prepare_generation
from gymnasium import spaces

from .experiments import V2_ACTION_DECODER, catalogue_normalization, settings
from .presentation import quiet_expected_outcomes
from .zone_hints import zone_hints


def _critical_checks(evaluation):
    """Get one vote per applicable official critical evaluator."""
    checks = {}
    for row in (evaluation.get("details") or {}).get("evaluator_results", ()):
        if row["group_key"] != "critical" or row["status"] == "not_applicable":
            continue
        key, passed = row["evaluator_key"], row["passed_threshold"]
        if row["status"] != "completed" or type(passed) is not bool or key in checks:
            raise RuntimeError("Invalid critical evaluator result")
        checks[key] = passed
    if False not in checks.values():
        raise RuntimeError("Critically invalid plan is missing a failed critical evaluator")
    # A geometry failure makes geometry-dependent votes unreliable.
    if checks.get("geometry_integrity") is False:
        return {"geometry_integrity": False}
    return checks


class FloorPlanEnv(gym.Env):
    """Choose normalized room-centre hints for one prepared MA2 solver attempt."""

    metadata = {"render_modes": []}

    def __init__(self, catalogue, *, split="train"):
        super().__init__()
        if isinstance(catalogue, (str, Path)):
            catalogue = json.loads(Path(catalogue).read_text(encoding="utf-8"))
        self.catalogue = copy.deepcopy(catalogue)
        v2 = catalogue.get("version") == 2
        splits = ("train", "validation", "test", "all") if v2 else ("train", "held_out", "all")
        if split not in splits:
            raise ValueError(f"Choose a split supported by this catalogue: {', '.join(splits)}")
        self.scenarios = [row for row in self.catalogue["scenarios"]
                          if split == "all" or row["split"] == split]
        if not self.scenarios:
            raise ValueError(f"No scenarios available for split {split!r}")
        self.room_ids = tuple(self.catalogue["room_ids"])
        if not self.room_ids or len(set(self.room_ids)) != len(self.room_ids):
            raise ValueError("Catalogue must have unique predefined room IDs")
        self.reward_config = self.catalogue["config"]["reward"]
        values = [self.reward_config[k] for k in ("infeasible", "feasible", "critically_valid", "quality_bonus_max", "speed_bonus_max")]
        if (any(type(x) not in (int, float) or not math.isfinite(x) for x in values)
                or not values[0] < values[1] < values[2] or min(values[3:]) < 0):
            raise ValueError("Invalid reward configuration")
        self.critical_bonus_max = self.reward_config.get("critical_bonus_max", 0.0)
        if (type(self.critical_bonus_max) not in (int, float)
                or not 0 <= self.critical_bonus_max < values[2] - values[1]):
            raise ValueError("Critical bonus must be nonnegative and stay below the valid reward tier")
        # Fixed across splits so a model sees the same normalization during evaluation.
        self.normalization = catalogue_normalization(self.catalogue["scenarios"])
        if v2 and (self.catalogue.get("action_decoder_version") != V2_ACTION_DECODER
                   or self.catalogue.get("normalization") != self.normalization):
            raise ValueError("V2 catalogue does not match the frozen observation and action contract")
        self.action_space = spaces.Box(-1.0, 1.0, shape=(2 * len(self.room_ids),), dtype=np.float32)
        self.observation_space = spaces.Box(0.0, np.inf, shape=(8 + 4 * len(self.room_ids),), dtype=np.float32)
        self.snapshot = None
        self.scenario = None
        self.episode_seed = None

    def _observation(self, snapshot):
        spec = snapshot["input"]["specification"]
        floor = spec["floor"]
        width, length = floor["width"], floor["length"]
        rooms = {str(room["id"]): room for room in spec["rooms"]}
        predefined = {key for key, room in rooms.items() if room["room_type"] != "hallway"}
        if predefined != set(self.room_ids) or len(rooms) != len(spec["rooms"]):
            raise ValueError("Prepared room inventory differs from catalogue")
        hallway = snapshot["hallway_selection"]
        zoning = next((item["settings"].get("enabled", True) for item in
                       snapshot["effective_solver"]["initial"]["hard_constraints"]
                       if item["key"] == "room_zoning"), False)
        values = [width / self.normalization["axis"], length / self.normalization["axis"],
                  width * length / self.normalization["area"],
                  (length / width) / self.normalization["aspect"],
                  snapshot["coverage"]["minimum_ratio"],
                  hallway["minimum"] / 10, hallway["maximum"] / 10]
        # Include zoning in each observation without relying on mutable external profiles.
        values.append(float(zoning))
        for room_id in self.room_ids:
            size = rooms[room_id]["size"]
            values.extend([size["min_width"] / self.normalization["axis"],
                           size["max_width"] / self.normalization["axis"],
                           size["min_area"] / self.normalization["area"],
                           size["max_area"] / self.normalization["area"]])
        observation = np.asarray(values, dtype=np.float32)
        if not np.isfinite(observation).all() or not self.observation_space.contains(observation):
            raise ValueError("Prepared observation is outside the observation space")
        return observation

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.snapshot = None
        options = options or {}
        selected = options.get("scenario_id")
        if selected is None:
            self.scenario = self.scenarios[int(self.np_random.integers(len(self.scenarios)))]
        else:
            self.scenario = next((row for row in self.scenarios if row["id"] == selected), None)
            if self.scenario is None:
                raise ValueError(f"Unknown scenario in selected split: {selected}")
        supplied_seed = options.get("solver_seed")
        if supplied_seed is not None and (type(supplied_seed) is not int or not 0 <= supplied_seed < 2**31 - 1):
            raise ValueError("solver_seed must be a nonnegative 31-bit integer")
        self.episode_seed = (int(self.np_random.integers(0, 2**31 - 1))
                             if supplied_seed is None else supplied_seed)
        snapshot = prepare_generation(self.scenario["request"], self.catalogue["profile"],
                                      **settings(self.catalogue["config"], self.episode_seed))
        floor = snapshot["input"]["specification"]["floor"]
        if (floor["width"], floor["length"]) != (self.scenario["width"], self.scenario["length"]):
            raise ValueError("Prepared dimensions differ from the catalogue")
        observation = self._observation(snapshot)
        self.snapshot = snapshot
        return observation, {"scenario_id": self.scenario["id"], "solver_seed": self.episode_seed}

    def step(self, action):
        if self.snapshot is None:
            raise RuntimeError("Call reset before each step")
        action = np.asarray(action, dtype=np.float32)
        if action.shape != self.action_space.shape or not np.isfinite(action).all() or not self.action_space.contains(action):
            raise ValueError("Action must be finite and within the action space")
        snapshot, self.snapshot = self.snapshot, None
        floor = snapshot["input"]["specification"]["floor"]
        v2 = self.catalogue.get("version") == 2
        if v2:
            points = zone_hints(snapshot, self.room_ids, action)
        else:
            points = {room_id: (float((action[2*i] + 1) * 0.5 * floor["width"]),
                                float((action[2*i+1] + 1) * 0.5 * floor["length"]))
                      for i, room_id in enumerate(self.room_ids)}
        with quiet_expected_outcomes():
            result = execute_generation(snapshot, hint_points=points, collect_diagnostics=True)
        attempts = result.get("attempts", [])
        if len(attempts) != 1:
            raise RuntimeError(f"Expected one solver attempt, got {len(attempts)}: {result.get('error')}")
        attempt = attempts[0]
        status = attempt.get("status")
        if status not in ("unknown", "infeasible", "feasible", "optimal"):
            raise RuntimeError(f"Solver execution failed: {status}: {result.get('error')}")
        error = result.get("error")
        expected_failure = status in ("unknown", "infeasible") and error and error.get("stage") == "initial" and error.get("type") == "RuntimeError" and error.get("message", "").startswith(status + ": ")
        if error and not expected_failure:
            raise RuntimeError(f"MA2 execution failed: {error}")
        if result.get("opening_error") or result.get("evaluation_error"):
            raise RuntimeError(f"MA2 evaluation failed: {result.get('opening_error') or result.get('evaluation_error')}")
        reward_config = self.reward_config
        components = {"base": reward_config["infeasible"], "quality": 0.0, "speed": 0.0}
        checks = None
        if self.critical_bonus_max:
            components["critical"] = 0.0
        score = None
        critical = None
        first = (attempt.get("details") or {}).get("first_feasible_seconds")
        if status in ("feasible", "optimal"):
            if first is None or not math.isfinite(first) or first < 0:
                raise RuntimeError("Solved attempt is missing valid first-feasible timing")
            scoring = result.get("evaluation") or {}
            evaluation = scoring.get("result") or {}
            critical = evaluation.get("passed_critical")
            if result.get("evaluation_status") not in ("completed", "invalid") or type(critical) is not bool:
                raise RuntimeError("Solved attempt has no usable critical evaluation")
            if (result["evaluation_status"] == "completed") != critical:
                raise RuntimeError("Critical evaluation status is inconsistent")
            components["base"] = reward_config["feasible"]
            if critical:
                score = evaluation.get("total_score")
                if type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 100:
                    raise RuntimeError("Solved attempt has no valid quality score")
                components["base"] = reward_config["critically_valid"]
                components["quality"] = reward_config["quality_bonus_max"] * score / 100
                components["speed"] = reward_config["speed_bonus_max"] * max(0, 1 - first / snapshot["initial_time_limit"])
            elif self.critical_bonus_max:
                checks = _critical_checks(scoring)
                components["critical"] = self.critical_bonus_max * (sum(checks.values()) / len(checks))
        reward = float(sum(components.values()))
        info = {"scenario_id": self.scenario["id"], "solver_seed": self.episode_seed,
                "solver_status": status, "attempt_count": len(attempts), "first_feasible_seconds": first,
                "passed_critical": critical, "total_score": score, "evaluation_status": result.get("evaluation_status"),
                "reward_components": components, "hints": points, "solver_duration_ms": attempt.get("duration_ms")}
        if checks is not None:
            info["critical_checks"] = checks
        if v2:
            info["action_decoder_version"] = V2_ACTION_DECODER
        return self._observation(snapshot), reward, True, False, info
