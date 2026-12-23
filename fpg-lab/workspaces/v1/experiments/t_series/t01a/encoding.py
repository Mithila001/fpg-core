"""Stable grid-index encoding for the T01A trial."""

from __future__ import annotations

import math

import numpy as np
from fpg_core.candidate_search import build_candidate_search_targets
from fpg_core.domain import CandidateMap, CandidatePoint, RoomType


class Encoding:
    def __init__(self, prepared):
        self.prepared = prepared
        self.grid = prepared.candidate_grid
        targets = build_candidate_search_targets(prepared.generation_spec)
        self.rooms = tuple(t for t in targets if t.room_type is not RoomType.HALLWAY)
        self.hallways = tuple(t for t in targets if t.room_type is RoomType.HALLWAY)
        self.count_range = prepared.hallway_room_count_range
        self.nodes = tuple(
            (x, y)
            for x in range(1, len(self.grid.x_positions) - 1)
            for y in range(1, len(self.grid.y_positions) - 1)
        )
        if len(self.hallways) != self.count_range.maximum:
            raise ValueError("Prepared hallway targets do not match the maximum count")
        if len(self.nodes) < len(targets):
            raise ValueError("The prepared grid cannot accommodate all reserved slots")
        self.slots = self.rooms + self.hallways

    def initialize(self, rng: np.random.Generator, count: int) -> np.ndarray:
        vectors = np.empty((count, 2 * len(self.slots) + 1), dtype=float)
        for vector in vectors:
            indexes = rng.choice(len(self.nodes), size=len(self.slots), replace=False)
            vector[:-1] = np.asarray([self.nodes[i] for i in indexes]).reshape(-1)
            vector[-1] = rng.integers(self.count_range.minimum, self.count_range.maximum + 1)
        return vectors

    def decode(self, proposal) -> tuple[CandidateMap, int]:
        vector = np.asarray(proposal, dtype=float)
        if vector.shape != (2 * len(self.slots) + 1,) or not np.isfinite(vector).all():
            raise ValueError("Proposal must be a finite vector with one coordinate pair per slot")
        # All allowed indices and counts are nonnegative: floor(x + 0.5) is half-up.
        hallway_count = min(
            self.count_range.maximum, max(self.count_range.minimum, math.floor(vector[-1] + 0.5))
        )
        active = self.rooms + self.hallways[:hallway_count]
        available = set(self.nodes)
        points = []
        repairs = 0
        for index, target in enumerate(active):
            x = min(len(self.grid.x_positions) - 2, max(1, math.floor(vector[2 * index] + 0.5)))
            y = min(len(self.grid.y_positions) - 2, max(1, math.floor(vector[2 * index + 1] + 0.5)))
            node = (x, y)
            if node not in available:
                # ponytail: linear scan per collision; use a spatial index if grids become expensive.
                px, py = self.grid.coordinates(x, y)
                node = min(
                    available,
                    key=lambda n: (
                        (self.grid.x_positions[n[0]] - px) ** 2
                        + (self.grid.y_positions[n[1]] - py) ** 2,
                        n,
                    ),
                )
                repairs += 1
            available.remove(node)
            px, py = self.grid.coordinates(*node)
            points.append(
                CandidatePoint(room_id=target.room_id, room_type=target.room_type, x=px, y=py)
            )
        candidate = CandidateMap(grid=self.grid, points=tuple(points))
        self.prepared.generation_spec_for_candidate(candidate)
        return candidate, repairs
