"""Pure bounded quality scoring and aggregation primitives."""

from __future__ import annotations

from math import isfinite


def bounded(value: float) -> float:
    if not isfinite(value):
        raise ValueError("score input must be finite")
    return min(100.0, max(0.0, float(value)))


def increasing(value: float, zero: float, preferred: float) -> float:
    if not (isfinite(value) and isfinite(zero) and isfinite(preferred)) or preferred <= zero:
        raise ValueError("increasing score requires finite values and preferred > zero")
    return bounded(100 * (value - zero) / (preferred - zero))


def decreasing(value: float, preferred: float, zero: float) -> float:
    if not (isfinite(value) and isfinite(preferred) and isfinite(zero)) or zero <= preferred:
        raise ValueError("decreasing score requires finite values and zero > preferred")
    return bounded(100 * (zero - value) / (zero - preferred))


def band(value: float, lower_zero: float, preferred_min: float, preferred_max: float, upper_zero: float) -> float:
    if not lower_zero < preferred_min <= preferred_max < upper_zero:
        raise ValueError("band thresholds must be ordered")
    if value < preferred_min:
        return increasing(value, lower_zero, preferred_min)
    if value <= preferred_max:
        return 100.0
    return decreasing(value, preferred_max, upper_zero)


def weighted_mean(values: list[tuple[float, float]]) -> float | None:
    active = [(score, weight) for score, weight in values if weight > 0]
    total = sum(weight for _, weight in active)
    return bounded(sum(score * weight for score, weight in active) / total) if total else None


def relative_aggregate(values: list[tuple[float | None, float]]) -> tuple[float | None, float]:
    """Return score and positive configured weight coverage; missing scores are not renormalized away."""
    active = [(score, weight) for score, weight in values if weight > 0]
    total = sum(weight for _, weight in active)
    present = [(score, weight) for score, weight in active if score is not None]
    coverage = sum(weight for _, weight in present) / total if total else 1.0
    score = sum(score * weight for score, weight in present) / total if total and len(present) == len(active) else None
    return (bounded(score) if score is not None else None, coverage)
