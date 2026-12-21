
"""Two-stage Gymnasium environment whose only feedback is T03-A."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import hypot

import gymnasium as gym
import numpy as np
from fpg_core.domain import RoomType

from .catalogue import MAX_ORDINARY_ROOMS
from .evaluation import evaluate
from .geometry import eligible_hallway_lengths, initial_candidate
from .settings import system_settings

TYPES = tuple(t.value for t in RoomType)
HALL = "hallway"
CATEGORIES = ("zone", "clearance", "occupancy", "distribution", "purity",
              "proximity", "adjacency", "circulation", "traffic")
DIRECTIONS = ("front", "back", "left", "right")


@dataclass(frozen=True)
class EnvConfig:
    movement: float = .10
    steps_per_object: int = 10
    zone_probability: float = .75
    quality_coefficient: float = 1.0

    def __post_init__(self):
        if not (0 < self.movement <= 1 and 0 <= self.zone_probability <= 1
                and np.isfinite(self.quality_coefficient) and self.quality_coefficient >= 0):
            raise ValueError("Invalid environment parameters")
        if type(self.steps_per_object) is not int or self.steps_per_object < 1:
            raise ValueError("steps_per_object must be a positive integer")


def bucket(value, options):
    return options[min(len(options) - 1, int((float(value) + 1) / 2 * len(options)))]


def zoning():
    hard = next(item["settings"] for item in system_settings()["floor_plan_solver"]["initial"]["hard_constraints"]
                if item["key"] == "room_zoning")
    return {row["room_type"]: set(row["prohibited"]) for row in hard["rules"]} if hard.get("enabled", True) else {}


def initialize(prepared, settings, rng, guided):
    w, h = prepared.floor.width, prepared.floor.length
    entries = initial_candidate(prepared, settings)
    forbidden = zoning()
    for room, point in zip(prepared.rooms, entries, strict=True):
        kind = room.room_type.value
        if guided:
            allowed = sorted(set(range(9)) - forbidden.get(kind, set()))
            preferred = sorted(set(allowed) & set(settings["preferred_zones"].get(kind, ())))
            cell = int(rng.choice(preferred or allowed))
            point["x"] = (cell % 3 + rng.random()) * w / 3
            point["y"] = (cell // 3 + rng.random()) * h / 3
        else:
            point["x"], point["y"] = rng.uniform(0, w), rng.uniform(0, h)
        if kind == HALL:
            point["length"] = int(rng.choice(eligible_hallway_lengths(room, prepared.size, settings)))
            point["orientation"] = str(rng.choice(("horizontal", "vertical")))
    return entries


def score(prepared, points, settings):
    # Reserve the shortest eligible hall lengths when sizing ordinary rooms.
    # The source evaluator still accounts for the actual hall area and geometry.
    reserve = sum(r.size.min_width * min(eligible_hallway_lengths(r, prepared.size, settings))
                  for r in prepared.rooms if r.room_type.value == HALL)
    return evaluate(prepared, {"specification_id": prepared.identity, "points": points},
                    settings=settings, fixed_reserve=reserve)


class HintEnv(gym.Env):
    def __init__(self, settings, scenarios, split="train", config=EnvConfig(), *, diagnostics=False):
        self.settings, self.config = settings, config
        self.diagnostics = diagnostics
        self.scenarios = {s["id"]: s for s in scenarios if s["split"] == split}
        if not self.scenarios:
            raise ValueError(f"No scenarios for {split}")
        self.hall_counts = range(settings["hallway_count"]["min"], settings["hallway_count"]["max"] + 1)
        self.max_objects = MAX_ORDINARY_ROOMS + max(self.hall_counts)
        self.blocked = zoning()
        self.groups = [set(g["members"]) for g in settings["purity"]["groups"]]
        self.action_space = gym.spaces.Box(-1, 1, shape=(6,), dtype=np.float32)
        features = 1 + len(TYPES) + 4 + 18 + len(self.groups) + 4 + 15
        self.row_features = features
        size = 10 + 4 * len(self.hall_counts) + 3 * len(CATEGORIES)
        size += self.max_objects * (features + 3 * self.max_objects)
        self.observation_space = gym.spaces.Box(0, 1, shape=(size,), dtype=np.float32)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        options = options or {}
        scenario_id = options.get("scenario_id")
        if scenario_id is None:
            scenario_id = self.np_random.choice(tuple(self.scenarios))
        self.scenario = self.scenarios[scenario_id]
        self.choices = self.scenario["choices"]
        self.prepared = next(iter(self.choices.values()))
        self.guided = options.get("guided")
        if self.guided is None:
            self.guided = self.np_random.random() < self.config.zone_probability
        self.forced_count = options.get("hallway_count")
        if self.forced_count is not None and self.forced_count not in self.choices:
            raise ValueError("Unavailable forced hallway count")
        self.points = self.current = self.best = self.best_points = None
        self.actions, self.selected = Counter(), Counter()
        self.initial_score = self.budget = self.remaining = self.count = 0
        return self._observation(), {"scenario": self.scenario["id"]}

    def step(self, action, *, greedy=False):
        action = np.asarray(action)
        if action.shape != (6,) or not np.isfinite(action).all():
            raise ValueError("Expected six finite actions")
        action = np.clip(action, -1, 1)
        if self.points is None:
            self.count = self.forced_count or bucket(action[0], tuple(self.choices))
            self.prepared = self.choices[self.count]
            self.points = initialize(self.prepared, self.settings, self.np_random, self.guided)
            self.current = self.best = score(self.prepared, self.points, self.settings)
            self.initial = self.current
            self.best_points = [point.copy() for point in self.points]
            self.initial_score = self.current["score"]
            self.budget = self.remaining = self.config.steps_per_object * len(self.points)
            return self._observation(), 0.0, False, False, {}
        if not self.remaining:
            raise RuntimeError("Reset the environment after the episode")
        index = bucket(action[1], range(len(self.points)))
        point, room = self.points[index], self.prepared.rooms[index]
        before = point.copy() if self.diagnostics or greedy else None
        w, h = self.prepared.floor.width, self.prepared.floor.length
        dx, dy = map(float, action[2:4])
        norm = hypot(dx, dy)
        scale = self.config.movement * min(w, h) / max(1, norm)
        x, y = point["x"] + dx * scale, point["y"] + dy * scale
        point["x"] = min(w, max(0, x))
        point["y"] = min(h, max(0, y))
        if room.room_type.value == HALL:
            point["orientation"] = bucket(action[4], ("horizontal", "vertical"))
            point["length"] = bucket(action[5], eligible_hallway_lengths(room, self.prepared.size, self.settings))
        previous = self.current["score"]
        proposed = score(self.prepared, self.points, self.settings)
        delta = proposed["score"] - previous
        if self.diagnostics:
            old_shape = self.current["footprints"][index]
            new_shape = proposed["footprints"][index]
            self.selected[room.room_type.value] += 1
            self.actions.update({
                "changed": (old_shape["axis"], old_shape["radius"]) != (new_shape["axis"], new_shape["radius"]),
                "improving": delta > 0,
                "regressing": delta < 0, "unchanged": delta == 0,
                "movement": hypot(point["x"] - before["x"], point["y"] - before["y"]),
                "clipped": x != point["x"] or y != point["y"], "movement_capped": norm > 1,
                "orientation": point.get("orientation") != before.get("orientation"),
                "length": point.get("length") != before.get("length"),
            })
        if greedy and delta <= 0:
            self.points[index] = before
        else:
            self.current = proposed
        if self.current["score"] > self.best["score"]:
            self.best = self.current
            self.best_points = [entry.copy() for entry in self.points]
        self.remaining -= 1
        done = self.remaining == 0
        reward = (self.current["score"] - previous) / 100
        if done:
            reward += self.config.quality_coefficient * self.best["score"] / 100
        return self._observation(), reward, done, False, self.summary() if done else {}

    def summary(self):
        result = {"scenario": self.scenario["id"], "hallway_count": self.count,
                "guided": bool(self.guided), "initial_score": self.initial_score,
                **{key: self.best[key] for key in ("score", "critical_score", "functional_score")},
                "improvement": self.best["score"] - self.initial_score,
                "adjustments": self.budget}
        if self.diagnostics:
            result.update(family=self.scenario["family"], actions=dict(self.actions),
                          selections=dict(self.selected), final_score=self.current["score"],
                          episode_reward=(self.current["score"] - self.initial_score
                                          + self.config.quality_coefficient * self.best["score"]) / 100)
        return result

    def _observation(self):
        p = self.prepared
        w, h = p.floor.width, p.floor.length
        floor_area = w * h
        current = self.current
        diagnostics = current["evaluators"] if current else {}
        scores = [0, 0, 0] if not current else [current[k] / 100 for k in ("score", "critical_score", "functional_score")]
        header = [w / 500, h / 500, floor_area / 250000, self.points is not None,
                  self.remaining / max(1, self.budget), self.count / 10, *scores]
        for count in self.hall_counts:
            choice = self.choices.get(count)
            header += ([1, choice.floor.width / 500, choice.floor.length / 500,
                        sum(r.size.min_area for r in choice.rooms) / (choice.floor.width * choice.floor.length)]
                       if choice else [0] * 4)
        for category in CATEGORIES:
            metric = diagnostics.get(category, {})
            critical, functional = metric.get("critical"), metric.get("functional")
            header += [(critical or 0) / 100, (functional or 0) / 100,
                       (int(critical is not None) + 2 * int(functional is not None)) / 3]
        header.append(self.best["score"] / 100 if self.best else 0)
        rows = np.zeros((self.max_objects, self.row_features), dtype=np.float32)
        links = np.zeros((3, self.max_objects, self.max_objects), dtype=np.float32)
        occ = {r["room_id"]: r for r in diagnostics.get("occupancy", {}).get("details", ())}
        exposure = diagnostics.get("clearance", {}).get("details", {})
        exterior = {(r["room_id"], r["direction"]): r for r in exposure.get("opportunities", ())}
        adjacency = {r["room_id"]: r["score"] for r in diagnostics.get("adjacency", {}).get("details", ())}
        footprints = current["footprints"] if current else None
        ids = {str(r.id): i for i, r in enumerate(p.rooms)}
        for i, room in enumerate(p.rooms):
            kind, identity, size = room.room_type.value, str(room.id), room.size
            point = self.points[i] if self.points else {}
            shape = footprints[i] if footprints else {}
            axis = shape.get("axis", ((0, 0),))
            diameter = 2 * shape.get("radius", 0)
            findings = occ.get(identity, {})
            blocked, preferred = self.blocked.get(kind, ()), self.settings["preferred_zones"].get(kind, ())
            exposure_required = {
                "veranda": (1, 0, 1, 1), "garage": (1, 0, 1, 1),
                "living_room": (not any(r.room_type.value == "veranda" for r in p.rooms), 0, 0, 0),
                "bedroom": (1, 1, 1, 1), "kitchen": (1, 1, 1, 1),
                "bathroom": (0, 1, 1, 1), "attached_bathroom": (0, 1, 1, 1),
                HALL: (0, 1, 0, 0),
            }.get(kind, (0, 0, 0, 0))
            rows[i] = [1, *(kind == t for t in TYPES), size.min_width / 500, size.max_width / 500,
                       size.min_area / floor_area, size.max_area / floor_area,
                       *(c in blocked for c in range(9)), *(c in preferred for c in range(9)),
                       *(kind in g for g in self.groups), *exposure_required,
                       point.get("x", 0) / w, point.get("y", 0) / h,
                       shape.get("nominal_area", 0) / floor_area,
                       (abs(axis[-1][0] - axis[0][0]) + diameter) / w,
                       (abs(axis[-1][1] - axis[0][1]) + diameter) / h,
                       shape.get("orientation") == "horizontal", shape.get("orientation") == "vertical",
                       point.get("length", 0) / 500, findings.get("overlap", 0), findings.get("overflow", 0),
                       adjacency.get(identity, 100) / 100 if current else 0,
                       *(exterior.get((identity, side), {}).get("longest", 0) / max(w, h) for side in DIRECTIONS)]
        for rel in p.room_relations:
            for target in rel.target_room_ids:
                links[0 if rel.strength.value == "hard" else 1, ids[str(rel.source_room_id)], ids[str(target)]] = 1
                if rel.match_policy.value == "and":
                    links[2, ids[str(rel.source_room_id)], ids[str(target)]] = 1
        return np.clip(np.concatenate((np.asarray(header, dtype=np.float32), rows.ravel(), links.ravel())), 0, 1)


def summarize_behavior(episodes):
    actions, selections, counts = Counter(), Counter(), Counter()
    by_family = defaultdict(Counter)
    retained = 0
    for row in episodes:
        actions.update(row["actions"])
        selections.update(row["selections"])
        count = str(row["hallway_count"])
        counts[count] += 1
        by_family[row["family"]][count] += 1
        retained += row["improvement"] == 0
    total = selections.total()
    halls = selections[HALL]
    return {
        "episodes": len(episodes), "adjustments": total,
        "hallway_counts": dict(counts),
        "hallway_counts_by_family": {key: dict(value) for key, value in by_family.items()},
        "selections_by_type": dict(selections),
        "selection_pct_by_type": {key: 100 * value / total for key, value in selections.items()},
        **{f"{key}_pct": 100 * actions[key] / max(1, total)
           for key in ("changed", "improving", "regressing", "unchanged", "clipped", "movement_capped")},
        "retained_initial_pct": 100 * retained / max(1, len(episodes)),
        "mean_movement": actions["movement"] / max(1, total),
        "hallway_orientation_change_pct": 100 * actions["orientation"] / max(1, halls),
        "hallway_length_change_pct": 100 * actions["length"] / max(1, halls),
    }
