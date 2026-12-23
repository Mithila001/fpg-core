"""Lab catalogue of active experiment workspaces."""

from importlib import import_module

from nicegui import ui

from fpg_lab.foundation.discovery import discover

from .components import action_button, format_experiment_code, shell


def register_pages():
    series = {}
    for family, code, module_name in discover():
        handler = getattr(import_module(module_name), "register_pages", None)
        if handler is not None:
            series.setdefault(family, {})[code] = handler()

    @ui.page("/")
    def home():
        shell("Experiments")
        for experiments in series.values():
            if not experiments:
                continue
            with ui.element("div").classes("w-full grid gap-3").style(
                "grid-template-columns: repeat(auto-fill, minmax(285px, 1fr))"
            ):
                for code, (title, description) in experiments.items():
                    with ui.card().classes("w-full h-full p-4 gap-2"):
                        ui.label(format_experiment_code(code)).classes("font-mono tracking-wide lab-accent")
                        ui.label(title).classes("text-lg font-bold")
                        ui.label(description).classes("lab-muted text-sm flex-1")
                        action_button("Open", on_click=lambda experiment=code: ui.navigate.to(
                            f"/experiments/{experiment}"
                        )).props("dense outline")
