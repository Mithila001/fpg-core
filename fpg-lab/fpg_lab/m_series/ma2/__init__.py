"""Register M-A-2 without opening its data store until the first visit."""
from .pipeline import GenerationResult, execute_generation, generate, prepare_generation


def register_pages(_lab_runtime=None):
    from nicegui import app, ui
    runtime = None

    def get_runtime():
        nonlocal runtime
        if runtime is None:
            from .runtime import Runtime
            runtime = Runtime()
        return runtime

    @ui.page("/experiments/ma2")
    async def setup():
        from .ui import main_page
        await main_page(get_runtime(), standalone=_lab_runtime is None)

    @ui.page("/experiments/ma2/runs/{run_id}")
    async def result(run_id: int):
        from .ui import run_page
        await run_page(get_runtime(), run_id, standalone=_lab_runtime is None)

    def shutdown():
        if runtime is not None:
            runtime.close()

    app.on_shutdown(shutdown)
    return "Flagship Solver Workspace", "Requirements → preprocess → solve → refine → post-process → score"
