"""Independent floor-plan evaluation experiment."""


def register_pages():
    from nicegui import ui

    @ui.page("/experiments/t04a")
    async def input_page():
        from .ui import input_view
        await input_view()

    @ui.page("/experiments/t04a/results")
    async def results_page():
        from .ui import results_view
        await results_view()
