"""Optional T01A route and catalogue registration."""


def register_pages() -> tuple[str, str]:
    from nicegui import app, ui

    @ui.page("/experiments/t01a")
    async def setup() -> None:
        from .ui import setup_page

        await setup_page()

    @ui.page("/experiments/t01a/runs/{run_id}")
    async def result(run_id: str) -> None:
        from .ui import result_page

        await result_page(run_id)

    def shutdown():
        from .worker import shutdown as stop

        stop()

    def recover_runs():
        from . import storage

        storage.runs()

    app.on_startup(recover_runs)
    app.on_shutdown(shutdown)
    return "Quality-Diversity Candidate Search", "MAP-Elites hint map exploration"
