"""The catalogue only uses active experiment packages that expose UI pages."""

from types import SimpleNamespace

from fpg_lab.experiments import m_series, t_series


def test_retained_experiments_discover_ui_routes(monkeypatch):
    for series, register, identifiers in (
        (m_series, m_series.register_flagships, ("ma1", "ma2")),
        (t_series, t_series.register_trials, ("t01a", "t02a", "t03a")),
    ):
        imports = []

        def import_package(name):
            ident = name.rsplit(".", 1)[-1]
            imports.append(ident)
            return SimpleNamespace(register_pages=lambda: (ident, "description"))

        monkeypatch.setattr(series, "import_module", import_package)
        assert tuple(register()) == identifiers
        assert tuple(imports) == identifiers


def test_headless_trial_is_omitted_from_catalogue(monkeypatch):
    monkeypatch.setattr(t_series, "iter_modules", lambda _: [
        SimpleNamespace(name="t99a", ispkg=True),
    ])
    monkeypatch.setattr(t_series, "import_module", lambda _: SimpleNamespace())
    assert t_series.register_trials() == {}
