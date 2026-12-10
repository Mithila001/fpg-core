"""Optional route registration; no research dependencies loaded at startup."""
from typing import TYPE_CHECKING

from nicegui import app, ui

if TYPE_CHECKING:
    from fpg_lab.runtime import LabRuntime


def register_pages(runtime: "LabRuntime") -> tuple[str, str]:
    @ui.page("/experiments/t02a")
    async def setup():
        from .ui import setup_page
        await setup_page(runtime)

    @ui.page("/experiments/t02a/runs/{run_id}")
    async def result(run_id: str):
        from .ui import result_page
        await result_page(run_id)

    def shutdown():
        from .worker import shutdown as stop
        stop()

    app.on_shutdown(shutdown)
    return "Sequence Pair Candidate Search", "MAP-Elites with rectangular layout evaluation"
