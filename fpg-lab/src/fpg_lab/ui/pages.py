"""Dashboard for UI-enabled experiments in all workspaces."""

import asyncio

from nicegui import ui

from .components import action_button, format_experiment_code, shell


def register_pages(workspaces, manager):
    @ui.page("/restart-workspace")
    def restart_workspace(workspace_id: str = "", route: str = ""):
        shell("Restart workspace", compact=True)
        workspace = next((item for item in workspaces if item.id == workspace_id), None)
        if workspace is None or not any(
            experiment.route == route and route for experiment in workspace.experiments
        ):
            ui.label("Unknown workspace or experiment route.")
            ui.link("Back to experiments", "/")
            return

        status = ui.label(f"Restarting {workspace.id.upper()}…")

        async def restart():
            try:
                url = await asyncio.to_thread(manager.open, workspace, route, restart=True)
            except (OSError, RuntimeError) as exc:
                status.set_text(str(exc))
                ui.link("Back to experiments", "/")
            else:
                ui.navigate.to(url)

        ui.timer(0.1, restart, once=True)

    @ui.page("/")
    def home():
        shell("Experiments")
        opening = False
        with ui.element("div").classes("w-full grid gap-3").style(
            "grid-template-columns: repeat(auto-fill, minmax(285px, 1fr))"
        ):
            for workspace in workspaces:
                for experiment in workspace.experiments:
                    if not experiment.route:
                        continue

                    async def open_experiment(workspace=workspace, experiment=experiment):
                        nonlocal opening
                        if opening:
                            return
                        opening = True
                        try:
                            url = await asyncio.to_thread(manager.open, workspace, experiment.route)
                        except (OSError, RuntimeError) as exc:
                            ui.notify(str(exc), type="negative", timeout=8000)
                        else:
                            ui.navigate.to(url)
                        finally:
                            opening = False

                    with ui.card().classes("w-full h-full p-4 gap-2"):
                        with ui.row().classes("w-full items-center justify-between"):
                            ui.label(format_experiment_code(experiment.id)).classes(
                                "font-mono tracking-wide lab-accent"
                            )
                            ui.label(workspace.id.upper()).classes("lab-muted text-xs")
                        ui.label(experiment.title).classes("text-lg font-bold")
                        ui.label(experiment.description).classes("lab-muted text-sm flex-1")
                        action_button("Open", on_click=open_experiment).props("dense outline")
