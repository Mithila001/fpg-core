"""Isolated T03-A hint-map evaluation experiment."""


def register_pages(runtime):
    from nicegui import ui
    @ui.page("/experiments/t03a")
    async def page():
        from .ui import start_page
        await start_page()

    @ui.page("/experiments/t03a/configure")
    async def configure():
        from .ui import configure_page
        await configure_page()

    @ui.page("/experiments/t03a/results/{evaluation_id}")
    async def result(evaluation_id):
        from .ui import result_page
        await result_page(evaluation_id)

    @ui.page("/experiments/t03a/comparison/{evaluation_id}")
    async def comparison(evaluation_id):
        from .ui import comparison_page
        await comparison_page(evaluation_id)

    return "Hint map evaluation", "Approximate evaluation of spatial hints"
