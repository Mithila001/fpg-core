"""Register M-A-1 without opening its data store until the first visit."""


def register_pages(*, standalone=False):
    from nicegui import app, ui

    runtime = None

    def get_runtime():
        nonlocal runtime
        if runtime is None:
            from .runtime import Runtime
            runtime = Runtime()
        return runtime

    @ui.page("/experiments/ma1")
    async def setup():
        from .ui import main_page
        await main_page(get_runtime(), standalone=standalone)

    @ui.page("/experiments/ma1/runs/{run_id}")
    async def result(run_id: int):
        from .ui import run_page
        await run_page(get_runtime(), run_id, standalone=standalone)

    def shutdown():
        if runtime is not None:
            runtime.close()

    app.on_shutdown(shutdown)
    return "Flagship Solver Workspace", "Requirements → preprocess → solve → refine → post-process → score"
