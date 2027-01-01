"""Experiment preparation and discovery; never launches an external agent."""

from __future__ import annotations

import json
import os
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from infrastructure.experiment_history import ExperimentHistory
from infrastructure.experiment_preparation import prepare_experiment
from infrastructure.experiment_runtime import DEFAULT_RECORDING_ROOT, ExperimentConfig
from nicegui import run, ui

from fpg_lab.ui.components import action_button, shell

from .__main__ import ROOT
from .monitor import recording_root
from .workspace_style import (
    experiment_launch_prompt,
    readable,
    score_text,
    status_class,
    target_achievement_label,
    workspace_style,
)

MANAGER_ROUTE = "/experiments/t04a"
MONITOR_ROUTE = MANAGER_ROUTE + "/ai-experiments"
MANUAL_ROUTE = MANAGER_ROUTE + "/manual"


def codex_configuration(*, interpreter: str, cwd: Path, recording_root: Path | None = None) -> str:
    """Build stable MCP TOML without writing host files or binding an experiment."""
    def absolute(value: str | Path) -> str:
        raw = os.fspath(value)
        if len(raw) >= 3 and raw[1] == ":" and raw[2] in "\\/":
            return raw
        return str(Path(raw).expanduser().resolve())

    root = absolute(recording_root if recording_root is not None else DEFAULT_RECORDING_ROOT)
    args = ["-m", "infrastructure.mcp_server"]
    if root != absolute(DEFAULT_RECORDING_ROOT):
        args.extend(["--recording-root", root])
    return (
        "[mcp_servers.fpg_v3]\n"
        f"command = {json.dumps(interpreter, ensure_ascii=False)}\n"
        f"args = {json.dumps(args, ensure_ascii=False)}\n"
        f"cwd = {json.dumps(absolute(cwd), ensure_ascii=False)}\n"
        "startup_timeout_sec = 60\n"
        "tool_timeout_sec = 120\n"
    )


def monitor_url(experiment_id: str) -> str:
    return f"{MONITOR_ROUTE}/{quote(experiment_id, safe='')}"


def _history_row(record: dict) -> tuple:
    best = record.get("best_candidate") or {}
    summary = record.get("status_summary") if isinstance(record.get("status_summary"), dict) else {}
    achieved = summary.get("target_achieved", record.get("target_achieved"))
    return (record["experiment_id"], record.get("created_at"), record.get("status", "unknown"),
            best.get("quality_score"), record.get("experiment_type", "external_ai"), achieved)


def _positive_integer(value, label: str) -> int:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0 or int(value) != value:
        raise ValueError(f"{label} must be a positive whole number.")
    return int(value)


async def manager_view() -> None:
    shell(None)
    ui.dark_mode().enable()
    workspace_style()
    history = ExperimentHistory(recording_root())
    with ui.column().classes("t04-root t04-manager gap-4"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("T-04-A · AI Experiments").classes("text-2xl font-semibold")
            with ui.row().classes("items-center gap-4"):
                action_button("MCP setup", role="subtle", on_click=lambda: setup_dialog.open()).props("dense")
                ui.link("Manual evaluator ↗", MANUAL_ROUTE).classes("t04-muted no-underline")
        setup_text = codex_configuration(interpreter=sys.executable, cwd=ROOT.parents[2], recording_root=history.root)
        with ui.dialog() as setup_dialog, ui.card().classes("w-full max-w-3xl p-5 gap-3"):
            ui.label("One-time MCP setup").classes("text-lg font-semibold")
            ui.label("Add this server entry to your MCP host configuration and restart the host once. Future experiments only require an experiment ID. Use /mcp in Codex to verify the connection and discovered tools.").classes("text-sm t04-muted")
            ui.code(setup_text, language="toml").classes("w-full max-h-64 overflow-auto")
            action_button("Copy TOML", role="general", icon="content_copy", on_click=lambda: ui.clipboard.write(setup_text))
        with ui.element("div").classes("t04-manager-grid"):
            with ui.column().classes("t04-panel"):
                ui.label("Experiment setup").classes("text-base font-semibold")
                mode = ui.toggle({"external": "External AI", "simulation": "Simulation"}, value="external").props("no-caps color=grey-9 toggle-color=blue-9 text-color=grey-3").classes("w-full")
                with ui.column().classes("w-full gap-3") as form:
                    def suggested_id():
                        return datetime.now(UTC).strftime("ai-%Y%m%d-%H%M%S-") + secrets.token_hex(2)
                    name = ui.input("Experiment ID", value=suggested_id()).props("outlined dense").classes("w-full")
                    ui.label("Requirements preset").classes("t04-muted")
                    preset = ui.toggle({"Full": "Full", "Average": "Average", "Example": "Example", "Custom": "Custom"}, value="Average").props("dense no-caps color=grey-9 toggle-color=blue-9 text-color=grey-3").classes("w-full")
                    custom = ui.input("Requirements path").props("outlined dense").classes("w-full")
                    custom.set_visibility(False)
                    preset.on_value_change(lambda e: custom.set_visibility(e.value == "Custom"))
                    policy_path_value = {"value": str(ROOT / "configuration.default.toml")}
                    with ui.row().classes("w-full items-center justify-between no-wrap"):
                        policy_label = ui.label("Default evaluation policy").classes("text-sm truncate")
                        def change_policy():
                            with ui.dialog() as policy_dialog, ui.card().classes("w-full max-w-2xl p-5 gap-3"):
                                ui.label("Evaluation policy").classes("text-lg font-semibold")
                                field = ui.input("Policy TOML path", value=policy_path_value["value"]).props("outlined").classes("w-full")
                                def apply_policy():
                                    policy_path_value["value"] = field.value.strip() or str(ROOT / "configuration.default.toml")
                                    policy_label.set_text("Default evaluation policy" if policy_path_value["value"] == str(ROOT / "configuration.default.toml") else Path(policy_path_value["value"]).name)
                                    policy_dialog.close()
                                action_button("Apply", role="general", on_click=apply_policy)
                            policy_dialog.open()
                        action_button("Change", role="subtle", on_click=change_policy).props("dense")
                    target = ui.number("Target quality / 100", value=90, min=0, max=100, step=1).props("outlined dense").classes("w-full")
                    with ui.row().classes("w-full items-start gap-2 no-wrap"):
                        seconds = ui.number("Time budget (s)", value=1200, min=1, step=1).props("outlined dense").classes("flex-1 min-w-0")
                        evaluations = ui.number("Evaluations", value=30, min=1, step=1).props("outlined dense").classes("flex-1 min-w-0")
                    error = ui.label().classes("t04-bad text-xs")
                    async def prepare():
                        if not prepare_button.enabled:
                            return
                        prepare_button.set_enabled(False)
                        try:
                            workspace = ROOT.parents[2]
                            paths = {"Full": ROOT / "requirements.default.toml", "Average": ROOT / "requirements.average.toml",
                                     "Example": ROOT / "fixtures/valid_no_hallway.requirements.json"}
                            req_path = paths.get(preset.value)
                            if req_path is None:
                                if not custom.value.strip():
                                    raise ValueError("Choose a requirements file.")
                                req_path = workspace / Path(custom.value).expanduser()
                            policy_path = workspace / Path(policy_path_value["value"]).expanduser()
                            config = ExperimentConfig(
                                experiment_id=name.value.strip(), requirements_path=req_path.resolve(), policy_path=policy_path.resolve(),
                                target_quality_score=target.value, max_duration_seconds=_positive_integer(seconds.value, "Time budget"),
                                max_evaluations=_positive_integer(evaluations.value, "Evaluation budget"), recording_root=history.root,
                            )
                            prepared_id = config.experiment_id
                            await run.io_bound(prepare_experiment, config)
                        except FileExistsError:
                            error.set_text("This experiment ID already exists. Choose a new one.")
                            prepare_button.set_enabled(True)
                            return
                        except Exception as exc:
                            error.set_text(str(exc))
                            prepare_button.set_enabled(True)
                            return
                        error.set_text("")
                        prepare_button.set_enabled(True)
                        name.set_value(suggested_id())
                        refresh()
                        prompt = experiment_launch_prompt(prepared_id)
                        with ui.dialog() as dialog, ui.card().classes("p-5 gap-3").style("width: 620px; max-width: 90vw"):
                            with ui.row().classes("w-full items-center justify-between"):
                                ui.label("Experiment prepared").classes("text-lg font-semibold")
                                action_button(icon="close", role="subtle", on_click=dialog.close).props("dense")
                            ui.label(prepared_id).classes("font-mono break-all")
                            action_button("Copy ID", role="subtle", icon="content_copy", on_click=lambda: ui.clipboard.write(prepared_id)).props("dense")
                            ui.code(prompt, language="text").classes("w-full")
                            with ui.row().classes("w-full justify-end"):
                                action_button("Copy prompt", role="general", icon="content_copy", on_click=lambda: ui.clipboard.write(prompt))
                                action_button("Open monitor", role="main", on_click=lambda: ui.navigate.to(monitor_url(prepared_id)))
                        dialog.open()
                    prepare_button = action_button("Prepare experiment", role="main", icon="settings", on_click=prepare).classes("w-full")
                with ui.column().classes("w-full gap-2") as simulation:
                    ui.label("Synthetic experiment driver is not implemented yet.").classes("t04-muted")
                simulation.set_visibility(False)
                def switch_mode(event):
                    form.set_visibility(event.value == "external")
                    simulation.set_visibility(event.value == "simulation")
                mode.on_value_change(switch_mode)
            with ui.column().classes("t04-panel"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Experiment history").classes("text-base font-semibold")
                    ui.label("Newest first").classes("t04-muted")
                with ui.element("div").classes("t04-history-row t04-muted").style("border-bottom: 1px solid #555"):
                    ui.label("Experiment")
                    ui.label("Status")
                    ui.label("Best score")
                    ui.label("")
                listing = ui.column().classes("w-full gap-0 t04-history")
        known: set[str] = set()
        signature = None
        def refresh():
            nonlocal signature, known
            rows = []
            for record in history.list_experiments():
                rows.append(_history_row(record))
            if rows == signature:
                return
            new_ids = {r[0] for r in rows} - known if signature is not None else set()
            listing.clear()
            with listing:
                if not rows:
                    ui.label("No experiments yet. Prepare an experiment to begin.").classes("t04-muted p-4")
                for exp_id, created, status, score, kind, achieved in rows:
                    with ui.element("a").props(f'href="{monitor_url(exp_id)}"').classes(
                        "t04-history-row" + (" t04-history-new" if exp_id in new_ids else "")
                    ):
                        with ui.column().classes("min-w-0 gap-0"):
                            ui.label(exp_id).classes("font-medium break-all")
                            timestamp = str(created or "").replace("T", " ")[:16]
                            ui.label(f"{'Simulation' if kind in {'simulation', 'synthetic'} else 'External AI'} · {timestamp} UTC" if timestamp else readable(kind)).classes("t04-muted")
                        with ui.column().classes("gap-0"):
                            ui.label("Active (recorded)" if status == "active" else readable(status)).classes(status_class(status) + " text-xs")
                            ui.label(target_achievement_label(status, achieved)).classes("t04-muted")
                        ui.label(score_text(score)).classes("font-semibold tabular-nums")
                        ui.icon("chevron_right").classes("t04-muted")
            signature = rows
            known = {r[0] for r in rows}
        refresh()
        ui.timer(1.0, refresh)
