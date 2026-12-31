"""Independent floor-plan evaluation experiment."""


def register_pages():
    from nicegui import ui
    from .manager import manager_view
    from .monitor import monitor_view
    from .ui import input_view, results_view

    @ui.page("/experiments/t04a")
    async def manager_page():
        await manager_view()

    @ui.page("/experiments/t04a/ai-experiments")
    async def manager_alias():
        await manager_view()

    @ui.page("/experiments/t04a/ai-experiments/{experiment_id}")
    async def ai_experiment_page(experiment_id: str):
        await monitor_view(experiment_id)

    @ui.page("/experiments/t04a/manual")
    async def input_page():
        await input_view()

    @ui.page("/experiments/t04a/results")
    async def results_page():
        await results_view()
