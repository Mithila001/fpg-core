"""Optional T01A route and catalogue registration."""

from typing import TYPE_CHECKING

from nicegui import app, ui

if TYPE_CHECKING:
    from fpg_lab.runtime import LabRuntime


def register_pages(runtime: "LabRuntime") -> tuple[str, str]:
    @ui.page("/experiments/t01a")
    async def setup() -> None:
        from .ui import setup_page

        await setup_page(runtime)

    @ui.page("/experiments/t01a/runs/{run_id}")
    async def result(run_id: str) -> None:
        from .ui import result_page

        await result_page(run_id)

    def shutdown():
        from .worker import shutdown as stop

        stop()

    def recover_runs():
        from . import storage

        if storage.ROOT.exists():
            for folder in storage.ROOT.iterdir():
                if folder.is_dir() and (folder / "manifest.json").exists():
                    try:
                        storage.recover(folder)
                    except (OSError, ValueError, KeyError):
                        continue

    app.on_startup(recover_runs)
    app.on_shutdown(shutdown)
    return "Quality-Diversity Candidate Search", "MAP-Elites and Optuna candidate search"
