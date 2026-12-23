"""Lab catalogue of active experiment workspaces."""

from nicegui import ui

from fpg_lab.experiments.m_series import register_flagships
from fpg_lab.experiments.t_series import register_trials

from .components import action_button, format_experiment_code, shell


def register_pages():
    series = (register_flagships(), register_trials())

    @ui.page("/")
    def home():
        shell("Experiments")
        for experiments in series:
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
