"""Planning placeholder for the future T01A setup and result workflow."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nicegui import ui

from fpg_lab.ui.components import action_button, shell

if TYPE_CHECKING:
    from fpg_lab.runtime import LabRuntime


async def setup_page(_runtime: LabRuntime) -> None:
    shell("T-01-A · Quality-Diversity Candidate Search", back_link="/")
    with ui.card().classes("w-full p-5 gap-3"):
        ui.label("Planning stage").classes("text-lg font-semibold")
        ui.label("Candidate search and evaluation are not implemented yet.").classes("lab-muted")
        action_button("Run", role="main").disable()
