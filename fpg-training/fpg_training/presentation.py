"""Small terminal presentation for catalogue and baseline runs."""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager


def table(headers, rows):
    values = [[str(value) for value in row] for row in rows]
    widths = [max(len(str(header)), *(len(row[i]) for row in values)) if values else len(str(header))
              for i, header in enumerate(headers)]
    print("  ".join(str(value).ljust(widths[i]) for i, value in enumerate(headers)))
    print("  ".join("-" * width for width in widths))
    for row in values:
        print("  ".join(value.ljust(widths[i]) for i, value in enumerate(row)))


def solver_settings(config, profile):
    solver = config["solver"]
    workers = profile["floor_plan_solver"]["initial"]["solver"]["num_search_workers"]
    print(f"Solver limit {solver['initial_time_limit']}s | workers {workers} | "
          f"hallways {solver['hallway_min']}-{solver['hallway_max']} | "
          f"zoning {solver['zoning_enabled']} | attempts 1 | refinement 0", flush=True)


class Progress:
    def __init__(self, total, context=""):
        self.total = total
        self.completed = 0
        self.started = time.monotonic()
        self.current = "Starting"
        self.context = context
        self.stop_event = threading.Event()
        self.thread = None

    def show(self):
        elapsed = time.monotonic() - self.started
        eta = (elapsed / self.completed * (self.total - self.completed)) if self.completed else None
        remaining = f"{eta:.0f}s" if eta is not None else "estimating"
        return f"[{self.completed}/{self.total}] {self.current} | elapsed {elapsed:.0f}s | remaining {remaining} {self.context}"

    def update(self, current, completed=None):
        self.current = current
        if completed is not None:
            self.completed = completed
        print(self.show(), flush=True)

    def __enter__(self):
        def report():
            while not self.stop_event.wait(5):
                print(self.show(), flush=True)
        self.thread = threading.Thread(target=report, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop_event.set()
        self.thread.join()


class _ExpectedSolverOutcome(logging.Filter):
    def filter(self, record):
        if not record.exc_info:
            return True
        exc = record.exc_info[1]
        return not (record.getMessage() == "MA2 execution failed at initial" and isinstance(exc, RuntimeError) and
                    (str(exc).startswith("unknown: ") or str(exc).startswith("infeasible: ")))


@contextmanager
def quiet_expected_outcomes():
    logger = logging.getLogger("fpg_lab.m_series.ma2.pipeline")
    outcome_filter = _ExpectedSolverOutcome()
    logger.addFilter(outcome_filter)
    try:
        yield
    finally:
        logger.removeFilter(outcome_filter)
