"""Discover active experiments without invoking page registration."""

from fpg_lab.foundation.discovery import discover


def test_catalogue_contains_retained_experiments():
    assert {(series, code) for series, code, _ in discover()} >= {
        ("m_series", "ma1"), ("m_series", "ma2"),
        ("t_series", "t01a"), ("t_series", "t02a"), ("t_series", "t03a"),
    }
