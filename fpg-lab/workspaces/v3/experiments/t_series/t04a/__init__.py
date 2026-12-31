"""Independent floor-plan evaluation experiment."""


def register_pages():
    from nicegui import ui
    from .monitor import monitor_view
    from .ui import input_view, results_view

    @ui.page("/experiments/t04a")
    async def input_page():
        await input_view()

    @ui.page("/experiments/t04a/results")
    async def results_page():
        await results_view()

    @ui.page("/experiments/t04a/ai-experiments")
    async def ai_experiments_page():
        await monitor_view()
