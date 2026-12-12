from __future__ import annotations

import json
import re
from collections.abc import Callable
from copy import deepcopy
from typing import Any, Literal

from nicegui import run, ui
from sqlalchemy.orm import Session

from fpg_lab.runtime import LabRuntime


async def profile_picker(runtime: LabRuntime) -> ui.select:
    from fpg_lab.services.common import SystemConfigurationService

    profiles = await db_call(
        runtime,
        lambda session: [
            (profile.id, profile.name, profile.is_active)
            for profile in SystemConfigurationService(session, runtime.codec).list(
                limit=500, offset=0
            )[0]
        ],
    )
    options = {profile_id: name for profile_id, name, _ in profiles}
    active = next((profile_id for profile_id, _, selected in profiles if selected), None)
    return ui.select(options, value=active, label="Profile").classes("min-w-64")


def shell(
    title: str | None, subtitle: str = "", *, compact: bool = False,
    back_link: str | None = None, show_shared_navigation: bool = True
) -> None:
    ui.colors(
        primary="#75beff",
        secondary="#b0b0b0",
        accent="#75beff",
        positive="#287a49",
        negative="#b6363d",
        warning="#cca700",
        info="#266fa9",
        dark="#252526",
        dark_page="#1e1e1e",
    )
    ui.add_css("""
        :root { color-scheme: dark; }
        .q-card, .q-table__container { border: 1px solid #3c3c3c; box-shadow: none; }
        .lab-workspace { background: #1e1e1e; color: #d4d4d4; }
        .lab-header { background: #181818; color: #d4d4d4; border-color: #3c3c3c; }
        .lab-panel { background: #252526; border-color: #3c3c3c; }
        .lab-text { color: #d4d4d4; }
        .lab-muted, .q-field--dark .q-field__label { color: #b0b0b0; }
        .lab-accent { color: #75beff; }
        /* Semantic actions: filled main / general / danger, neutral ghost for low-priority controls. */
        .bg-primary { --q-primary: #005fb8; }
        .lab-action-button.q-btn--outline.lab-action-general,
        .lab-action-button.q-btn--flat.lab-action-general { color: #80bfff !important; }
        .lab-action-button.q-btn--outline.lab-action-main,
        .lab-action-button.q-btn--flat.lab-action-main { color: #83d6a4 !important; }
        .lab-action-button.q-btn--outline.lab-action-danger,
        .lab-action-button.q-btn--flat.lab-action-danger { color: #ff9397 !important; }
        .lab-action-button.lab-action-subtle { color: #c7c7c7 !important; }
        .lab-action-button.q-btn--standard .q-btn__content { color: #ffffff; }
        .q-field--outlined .q-field__control:before { border-color: #6b6b6b; }
        a:focus-visible, .q-btn:focus-visible { outline: 2px solid #75beff; outline-offset: 3px; }

        .lab-setup-grid {
            display: grid; width: 100%; grid-template-columns: minmax(0, 1fr) minmax(280px, 340px);
            gap: 12px; align-items: stretch; min-height: min(650px, calc(100dvh - 150px));
        }
        .lab-setup-main, .lab-setup-sidebar {
            min-width: 0; padding: 12px; gap: 10px; background: #252526;
            border: 1px solid #3c3c3c; border-radius: 5px;
        }
        .lab-setup-plot { width: 100%; height: clamp(420px, 65dvh, 850px); }
        .lab-record-grid { display: grid; width: 100%; grid-template-columns: minmax(220px, 280px) minmax(0, 1fr); gap: 12px; align-items: stretch; }
        .lab-record-list { max-height: 70dvh; overflow-y: auto; width: 100%; }
        @media (max-width: 850px) { .lab-setup-grid, .lab-record-grid { grid-template-columns: 1fr; } }

        /* Shared desktop result workspace; avoid document-level scrolling. */
        .q-page:has(.lab-result-root) { height: 0; }
        .lab-result-root {
            width: 100%; max-width: none !important;
            padding: 0 12px 12px !important;
            height: 100%;
            min-height: 0;
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }
        .lab-result-frame { width: 100%; height: 100%; min-height: 0; gap: 0; }
        .lab-result-toolbar {
            width: 100%; flex: 0 0 auto; min-height: 50px;
            display: flex; align-items: center; justify-content: space-between;
            gap: 8px; padding: 6px 4px; border-bottom: 1px solid #3c3c3c;
        }
        .lab-result-view-switch { flex: 0 0 auto; }
        .lab-result-grid {
            display: grid; width: 100%; flex: 1 1 auto; min-height: 0; min-width: 0;
            grid-template-columns: minmax(0, 1fr) clamp(290px, 26.5vw, 390px);
            gap: 12px; padding-top: 10px;
        }
        .lab-result-main, .lab-result-sidebar {
            min-height: 0; min-width: 0; overflow-y: auto;
            overscroll-behavior: contain; scrollbar-gutter: stable;
            border: 1px solid #3c3c3c; border-radius: 5px;
            background: #252526;
        }
        .lab-result-main { overflow-x: hidden; }
        .lab-result-sidebar { padding: 12px; gap: 12px; align-items: stretch; }
        .lab-result-controls, .lab-result-context {
            width: 100%; min-width: 0; align-items: stretch; gap: 10px;
        }
        .lab-result-divider { background: #3c3c3c; }
        .lab-result-pane { width: 100%; min-width: 0; min-height: 100%; gap: 10px; padding: 10px; }
        .lab-primary-plot { width: 100%; min-width: 0; height: 100%; min-height: 420px; flex: 1 1 auto; }
        /* P01A's replay is nested one level deeper than the other canvas views.
           Give both containers a definite height so Plotly can use the full pane. */
        .lab-replay-pane { height: 100%; }
        .lab-replay-canvas { width: 100%; height: 100%; min-width: 0; min-height: 0; flex: 1 1 auto; }
        .lab-replay-canvas > .lab-primary-plot { height: 100% !important; }
        .lab-result-pane .q-table__container { max-width: 100%; }
        @media (max-width: 900px) {
            .q-page:has(.lab-result-root) { height: 0; }
        .lab-result-root { min-width: 850px; }
        }
        .nicegui-json-editor {
            --jse-background-color: #1e1e1e;
            --jse-text-color: #d4d4d4;
            --jse-panel-background: #252526;
            --jse-panel-border: 1px solid #3c3c3c;
            --jse-panel-color: #d4d4d4;
            --jse-panel-button-color: #d4d4d4;
            --jse-main-border: 1px solid #3c3c3c;
            --jse-menu-color: #ffffff;
            --jse-theme-color: #005fb8;
            --jse-theme-color-highlight: #0078d4;
            --jse-selection-background-color: #3c3c3c;
            --jse-selection-background-inactive-color: #252526;
            --jse-hover-background-color: #252526;
            --jse-context-menu-background: #252526;
            --jse-context-menu-color: #d4d4d4;
            --jse-modal-background: #252526;
            --jse-modal-code-background: #1e1e1e;
            --jse-overlay-background: #00000080;
            --jse-table-header-background: #252526;
            --jse-table-header-background-highlight: #3c3c3c;
            --jse-table-row-odd-background: #252526;
            --jse-navigation-bar-background: #252526;
            --jse-navigation-bar-dropdown-color: #d4d4d4;
            --jse-active-line-background-color: #2a2d2e;
            --jse-contents-background-color: #1e1e1e;
            --jse-a-color: #75beff;
            --jse-input-background: #1e1e1e;
            --jse-input-color: #d4d4d4;
            --jse-input-border: 1px solid #6b6b6b;
            --jse-value-color-string: #ce9178;
            --jse-key-color: #9cdcfe;
            --jse-value-color-number: #b5cea8;
            --jse-value-color-boolean: #569cd6;
            --jse-value-color-null: #b0b0b0;
            --jse-value-color-url: #75beff;
            --jse-delimiter-color: #b0b0b0;
        }
    """)
    with ui.header().classes("lab-header border-b shadow-none items-center gap-6"):
        ui.link("FPG Lab", "/").classes("text-xl font-bold no-underline lab-accent")
        if show_shared_navigation:
            for name, path in (
                ("Experiments", "/"),
                ("Configurations", "/configurations"),
                ("Templates", "/templates"),
            ):
                ui.link(name, path).classes("lab-text no-underline hover:underline")
    ui.query("body").classes("lab-workspace")
    if title is not None:
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(title).classes(
                "text-2xl font-semibold" if compact else "text-3xl font-semibold mt-5"
            )
            if back_link:
                ui.link("Back to experiments", back_link).classes("text-sm")
    if subtitle:
        ui.label(subtitle).classes("lab-muted mb-4")


ActionRole = Literal["main", "general", "subtle", "danger"]


def action_button(label: str | None = None, *, role: ActionRole = "general", **kwargs: Any) -> Any:
    """FPG-Lab action semantics; use role, not one-off color choices."""
    colors = {"main": "positive", "general": "info", "subtle": "secondary", "danger": "negative"}
    options = {"color": colors[role], **kwargs}
    button = (ui.button(**options) if label is None else ui.button(label, **options)).classes(
        f"lab-action-button lab-action-{role}"
    )
    if role == "subtle":
        button.props("flat")
    return button


def format_experiment_code(code: str) -> str:
    """Render IDs legibly without changing persisted IDs or URL paths."""
    match = (re.fullmatch(r"([a-zA-Z])(\d+)([a-zA-Z])", code)
             or re.fullmatch(r"([mM])([a-zA-Z])(\d+)", code))
    return "-".join(part.upper() for part in match.groups()) if match else code.upper()


async def db_call(runtime: LabRuntime, operation: Callable[[Session], Any]) -> Any:
    def call() -> Any:
        with runtime.database.session_factory() as session:
            return operation(session)

    return await run.io_bound(call)


def json_panel(title: str, value: Any) -> None:
    panel = ui.expansion(title).classes("w-full lab-panel border rounded-lg")

    def load(event):
        if event.value and not panel.default_slot.children:
            with panel:
                ui.code(json.dumps(value, indent=2, ensure_ascii=False), language="json").classes(
                    "w-full max-h-96 overflow-auto"
                )

    panel.on_value_change(load)


def set_editor(editor: ui.json_editor, value: Any) -> None:
    editor.properties["content"] = {"json": deepcopy(value)}
    editor.update()


async def editor_value(editor: ui.json_editor) -> dict[str, Any]:
    content = await editor.run_editor_method("get", timeout=5)
    if not isinstance(content, dict):
        raise ValueError("The JSON editor is still loading; try again")
    value = content["json"] if "json" in content else json.loads(content.get("text", ""))
    if not isinstance(value, dict):
        raise ValueError("Enter a JSON object")
    return value


def notify_error(exc: Exception) -> None:
    ui.notify(str(exc), type="negative", timeout=10000, multi_line=True)
