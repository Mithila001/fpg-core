"""The shared Lab catalogue must not require any T-series implementation."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fpg_lab.ui import pages


def test_missing_trial_package_is_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = Mock()

    def missing(name: str):
        raise ModuleNotFoundError(name, name=name)

    monkeypatch.setattr(pages, "import_module", missing)
    assert pages._register_trial_pages(runtime) == {}


def test_missing_transitive_dependency_is_not_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_name: str):
        raise ModuleNotFoundError("missing dependency", name="unexpected_dependency")

    monkeypatch.setattr(pages, "import_module", broken)
    with pytest.raises(ModuleNotFoundError, match="missing dependency"):
        pages._register_trial_pages(Mock())


def test_trial_routes_precede_existing_experiment_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    routes: list[str] = []
    runtime = Mock()
    baseline = dict(pages.EXPERIMENTS)

    def page(path: str):
        def register(handler):
            routes.append(path)
            return handler

        return register

    def register_trials(actual_runtime):
        assert actual_runtime is runtime
        page("/experiments/t99a")(lambda: None)
        return {"t99a": ("Trial", "Optional placeholder")}

    monkeypatch.setattr(pages.ui, "page", page)
    monkeypatch.setattr(
        pages, "import_module", lambda _name: SimpleNamespace(register_trials=register_trials)
    )
    pages.register_pages(runtime)

    assert "/" in routes
    assert routes.index("/experiments/t99a") < routes.index("/experiments/{flow}")
    assert pages.EXPERIMENTS == baseline
