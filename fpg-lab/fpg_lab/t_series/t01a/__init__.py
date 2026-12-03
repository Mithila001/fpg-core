"""T01A catalogue and route registration; the trial is not implemented yet."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nicegui import ui

if TYPE_CHECKING:
    from fpg_lab.runtime import LabRuntime


def register_pages(runtime: LabRuntime) -> tuple[str, str]:
    @ui.page("/experiments/t01a")
    async def setup() -> None:
        from .ui import setup_page

        await setup_page(runtime)

    return (
        "Quality-Diversity Candidate Search",
        "MAP-Elites candidate search and evaluation · Planning stage",
    )
