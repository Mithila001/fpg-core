"""T01A setup and saved run workspace."""

from __future__ import annotations

import importlib.util
import json
import re
from collections import deque
from copy import deepcopy
from itertools import islice

from nicegui import ui

from fpg_lab.database.serialization import row_document
from fpg_lab.services.common import FloorPlanTemplateService, SystemConfigurationService
from fpg_lab.ui.components import action_button, db_call, shell
from fpg_lab.ui.result_layout import ResultWorkspace
from fpg_lab.visualization.figures import candidate_map, figure

from . import storage
from .archive_canvas import ArchiveCanvas, install_canvas_script
from .config import Settings
from .ui_visuals import lineage_figure, render_lifecycle


def _score(value):
    return "—" if value is None else f"{value:.2f}"


def _title(value):
    return str(value or "").replace("_", " ").capitalize()


def _metric(label, initial="—"):
    with ui.column().classes("t01a-metric"):
        ui.label(label).classes("text-xs lab-muted")
        return ui.label(initial).classes("text-xl font-semibold tabular-nums")


def _field(widget, tooltip):
    widget.props("outlined dense").classes("w-full")
    widget.tooltip(tooltip)
    return widget


def _styles():
    ui.add_css("""
        .t01a-section { font-size: 16px; font-weight: 600; color: #e4e4e4; }
        .t01a-note { font-size: 12px; color: #aaa; line-height: 1.45; }
        .t01a-setup { grid-template-columns: minmax(0, 1fr) minmax(320px, 420px); }
        .t01a-metric { background: #1e1e1e; border: 1px solid #404040;
            border-radius: 6px; padding: 9px 12px; gap: 2px; min-width: 0; }
        .t01a-metric .nicegui-label { overflow-wrap: anywhere; }
        .t01a-panel { background: #202020; border: 1px solid #404040;
            border-radius: 6px; padding: 12px; min-width: 0; gap: 8px; }
        .t01a-split { display: grid; width: 100%; min-width: 0;
            grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); gap: 12px; align-items: stretch; }
        .t01a-plot { width: 100%; min-width: 0; height: clamp(380px, 54vh, 620px); }
        .t01a-history { width: 100%; min-width: 0; height: 260px; }
        .t01a-run-row { width: 100%; padding: 8px 10px; border-bottom: 1px solid #3c3c3c;
            gap: 8px; align-items: center; justify-content: space-between; }
        .t01a-run-row:hover { background: #303030; }
        .t01a-view.t01a-wide .lab-result-grid { grid-template-columns:minmax(0,1fr); }
        .t01a-view.t01a-wide .lab-result-sidebar { display:none; }
        .t01a-canvas-pane { height:100%; min-height:0; overflow:hidden; }
        .t01a-canvas-shell { position:relative; width:100%; flex:1 1 0; min-height:160px;
            overflow:hidden; background:#153f77; border:1px solid #434c59; border-radius:6px; }
        .t01a-native-canvas { position:absolute; inset:0; display:block; width:100%; height:100%;
            cursor:grab; touch-action:none; outline:none; }
        .t01a-native-canvas:active { cursor:grabbing; }
        .t01a-native-canvas:focus-visible { outline:2px solid #75beff; outline-offset:-2px; }
        .t01a-canvas-tooltip { display:none; pointer-events:none; position:absolute; z-index:3;
            white-space:pre-line; max-width:calc(100% - 12px); padding:8px 11px;
            font-size:12px; line-height:1.5; background:#20262f; color:#f0f2f6;
            border:1px solid #64748b; border-radius:5px; box-shadow:0 4px 14px #0007; }
        .t01a-canvas-hud { position:absolute; bottom:7px; left:8px; pointer-events:none;
            padding:4px 8px; background:#191b20e8; color:#c7d1df; font-size:11px;
            border-radius:4px; max-width:calc(100% - 16px); }
        .t01a-score-gradient { width:150px; height:9px; border-radius:3px;
            background:linear-gradient(90deg,#2c68da,#2fb1dc,#41bf84,#f4c740,#e03d3d); }
        .t01a-empty-swatch { width:12px; height:12px; border:1px solid #7186a5;
            border-radius:2px; background:#153f77; }
        .t01a-work-grid { display:grid; width:100%; min-width:0; align-items:start; gap:12px;
            grid-template-columns:minmax(0,1.25fr) minmax(0,1fr); }
        @media (max-width: 1280px) { .t01a-work-grid { grid-template-columns:1fr; } }
        .t01a-view .lab-result-view-switch .q-btn { padding: 7px 12px; }
        .t01a-view .lab-result-sidebar { gap: 12px; }
        .t01a-view .lab-result-pane { gap: 12px; padding: 12px; }
        @media (max-width: 1250px) { .t01a-split { grid-template-columns: 1fr; } }
        @media (max-width: 850px) { .t01a-setup { grid-template-columns: 1fr; } }
    """)


def _chart(title, *, geometry=False):
    fig = figure(title, geometry=geometry)
    fig.update_layout(
        title=None, paper_bgcolor="#202020", plot_bgcolor="#191919",
        margin=dict(l=48, r=20, t=15, b=48),
        font=dict(size=12, color="#d4d4d4"),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
    )
    return fig


def _history_chart(history, keys, *, coverage=False, score=False):
    fig = _chart("Coverage" if coverage else "Candidate quality" if score else "QD score")
    colors = {"best_score": "#75beff", "mean_score": "#b99bed",
              "qd_score": "#4ec9b0", "coverage": "#b99bed"}
    for key in keys:
        fig.add_scatter(
            x=[h["evaluated"] for h in history],
            y=[h.get(key) for h in history],
            mode="lines", name=_title(key),
            line=dict(color=colors[key], width=2),
        )
    fig.update_xaxes(title="Evaluations", rangemode="tozero")
    if coverage:
        fig.update_yaxes(range=[0, 1], tickformat=".0%")
    elif score:
        fig.update_yaxes(range=[0, 100])
    else:
        fig.update_yaxes(rangemode="tozero")
    if not history:
        fig.add_annotation(text="Waiting for the first committed batch", x=.5, y=.5,
                           xref="paper", yref="paper", showarrow=False)
    fig.update_layout(showlegend=len(keys) > 1, margin=dict(t=35 if len(keys) > 1 else 15))
    return fig


def _cell_label(cell):
    return f"X{cell[0] + 1} · Y{cell[1] + 1} · H{cell[2]}"



async def setup_page(runtime):
    shell("T-01-A · Quality-Diversity Candidate Search", compact=True, back_link="/")
    _styles()
    available = importlib.util.find_spec("ribs") is not None
    if not available:
        ui.label(
            "Install the trial dependencies: python -m pip install -r fpg_lab/t_series/t01a/requirements.txt"
        ).classes("text-orange-300")
    try:
        profiles, templates = await db_call(
            runtime,
            lambda session: (
                [
                    row_document(r)
                    for r in SystemConfigurationService(session, runtime.codec).list(
                        limit=500, offset=0
                    )[0]
                ],
                [
                    row_document(r)
                    for r in FloorPlanTemplateService(session).list(limit=500, offset=0)[0]
                ],
            ),
        )
    except Exception as exc:
        ui.label(str(exc)).classes("text-red-300")
        return
    with ui.element("div").classes("lab-setup-grid t01a-setup"):
        with ui.column().classes("lab-setup-main"):
            ui.label("Experiment input").classes("t01a-section")
            ui.label("Select a saved configuration and template. Edits apply only to this run.").classes("t01a-note")
            profile = _field(ui.select(
                {r["id"]: r["name"] for r in profiles},
                value=next((r["id"] for r in profiles if r["is_active"]), None),
                label="Configuration profile",
            ), "Saved preprocessing, circulation and scoring rules used by this run.")
            default = next(
                (r for r in templates if r["name"] == "Full Template (Default)"),
                templates[0] if templates else None,
            )

            def select_template(event):
                selected = next((r for r in templates if r["id"] == event.value), None)
                if selected:
                    request.set_value(json.dumps(selected["template_data"], indent=2))

            template = _field(ui.select(
                {r["id"]: r["name"] for r in templates},
                value=default["id"] if default else None,
                label="Request template",
                on_change=select_template,
            ), "Loads a saved floor plan request. Edits below do not change the saved template.")
            ui.label("Floor plan request").classes("t01a-section mt-2")
            request = ui.textarea(
                "Request JSON",
                value=json.dumps(default["template_data"], indent=2) if default else "{}",
            ).classes("w-full").props(
                'outlined input-style="font-family: monospace; min-height: 360px; max-height: 55vh; overflow-y: auto"'
            ).tooltip("Run-local room requirements and floor limits, in the request format.")
        with ui.column().classes("lab-setup-sidebar"):
            ui.label("Search settings").classes("t01a-section")
            ui.label("MAP-Elites · Gaussian mutation").classes("font-medium lab-accent")
            with ui.grid(columns=2).classes("w-full gap-3"):
                evaluations = _field(ui.number("Max evaluations", value=1000, min=1, precision=0),
                    "Maximum number of candidates to start evaluating, including rejected candidates.")
                seconds = _field(ui.number("Time limit (s)", value=60, min=0.1),
                    "Search time budget in seconds, excluding preprocessing. The current Core call may finish after the limit.")
            ui.label("Search stops when either limit is reached.").classes("t01a-note")
            seed = _field(ui.number("Random seed", value=42, min=0, precision=0),
                "Controls random initialization, elite sampling and mutation. A time-limited run can still vary in length.")
            with ui.expansion("Advanced settings", icon="tune").classes("w-full border rounded"):
                ui.label("Archive resolution").classes("font-semibold text-sm")
                with ui.grid(columns=2).classes("w-full gap-3"):
                    hbins = _field(ui.number("Horizontal bins", value=3, min=1, precision=0),
                        "Number of bins across the normalized left-to-right private/public relative position.")
                    vbins = _field(ui.number("Vertical bins", value=3, min=1, precision=0),
                        "Number of bins across the normalized front-to-rear private/public relative position.")
                ui.label("Hallway layers are determined from preprocessing.").classes("t01a-note")
                ui.label("Generation & mutation").classes("font-semibold text-sm mt-2")
                batch = _field(ui.number("Batch size", value=16, min=1, precision=0),
                    "Number of candidates proposed together before the archive is updated. Evaluations remain sequential.")
                with ui.grid(columns=2).classes("w-full gap-3"):
                    csigma = _field(ui.number("Coordinate sigma", value=1.5, min=0.001),
                        "Standard deviation of Gaussian room-position changes, in grid-index steps. Higher means broader mutations.")
                    hsigma = _field(ui.number("Hallway sigma", value=1, min=0.001),
                        "Standard deviation of changes to the proposed hallway count before circulation refinement.")
                diagnostics = ui.checkbox("Detailed diagnostics").tooltip(
                    "Collect additional internal evaluation details. This may increase execution time and saved data size."
                )
            message = ui.label().classes("text-red-300")

            async def start():
                try:
                    from .worker import start as start_worker

                    selected_profile = next(r for r in profiles if r["id"] == profile.value)
                    selected_template = next(
                        (r for r in templates if r["id"] == template.value), None
                    )
                    settings = Settings(
                        evaluations=int(evaluations.value),
                        seconds=float(seconds.value),
                        batch_size=int(batch.value),
                        seed=int(seed.value),
                        horizontal_bins=int(hbins.value),
                        vertical_bins=int(vbins.value),
                        coordinate_sigma=float(csigma.value),
                        hallway_sigma=float(hsigma.value),
                        diagnostics=bool(diagnostics.value),
                    )
                    payload = json.loads(request.value)
                    runtime.codec.validate_payload(selected_profile["configuration_data"])
                    from fpg_lab.inputs import FloorPlanRequest

                    FloorPlanRequest.model_validate(payload)
                    provenance = {
                        "profile_id": selected_profile["id"],
                        "profile_hash": selected_profile["config_hash"],
                        "template_id": template.value,
                        "template_name": selected_template["name"] if selected_template else None,
                    }
                    path = start_worker(
                        payload,
                        deepcopy(selected_profile["configuration_data"]),
                        settings,
                        provenance,
                    )
                    ui.navigate.to(f"/experiments/t01a/runs/{path.name}")
                except Exception as exc:
                    message.set_text(str(exc))

            button = action_button("Start search", role="main", icon="play_arrow", on_click=start).classes("w-full").props("no-caps")
            if not available or not profiles or not templates:
                button.disable()
            ui.separator()
            ui.label("Recent runs").classes("t01a-section")
            with ui.column().classes("w-full gap-0 max-h-64 overflow-y-auto"):
                found = False
                if storage.ROOT.exists():
                    for folder in sorted(
                        storage.ROOT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True
                    )[:20]:
                        if not (folder / "manifest.json").exists():
                            continue
                        try:
                            info = storage.recover(folder)
                        except (OSError, ValueError, KeyError):
                            continue
                        found = True
                        with ui.row().classes("t01a-run-row"):
                            with ui.column().classes("gap-0"):
                                ui.link(folder.name[:8], f"/experiments/t01a/runs/{folder.name}").classes("font-medium no-underline")
                                kind = "Legacy Optuna" if info.get("settings", {}).get("engine") == "optuna" else "MAP-Elites"
                                ui.label(f"{kind} · {info.get('evaluated', 0)} evaluations").classes("t01a-note")
                            ui.label(_title(info.get("status"))).classes("text-xs lab-muted")
                if not found:
                    ui.label("No saved runs yet.").classes("t01a-note")


async def result_page(run_id):
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        shell("T01A · Unknown run", back_link="/experiments/t01a")
        return
    path = storage.ROOT / run_id
    try:
        manifest = storage.recover(path)
    except (OSError, ValueError):
        shell("T01A · Run not found", back_link="/experiments/t01a")
        return

    _styles()
    install_canvas_script()
    workspace = ResultWorkspace(
        f"T01A · {run_id[:8]}",
        back_link="/experiments/t01a",
        views=("Heatmap", "Parallel", "Details"),
        default="Heatmap",
    )
    root = ui.query(".nicegui-content")
    root.classes("t01a-view t01a-wide")
    state = {
        "manifest": manifest, "selected": None, "last_key": None,
        "last_current": None, "playing": False, "replay_max": 0,
        "cancel_requested": False, "replay_record": None,
    }
    cancel_buttons = []
    with workspace.controls:
        ui.label("Run overview").classes("t01a-section")
        status = ui.label().classes("font-semibold")
        stop_reason = ui.label().classes("t01a-note")
        ui.label("Candidate budget").classes("text-xs lab-muted")
        evaluation_progress = ui.linear_progress(value=0, show_value=False).classes("w-full")
        evaluation_text = ui.label().classes("text-sm tabular-nums")
        ui.label("Search time").classes("text-xs lab-muted")
        time_progress = ui.linear_progress(value=0, show_value=False, color="info").classes("w-full")
        time_text = ui.label().classes("text-sm tabular-nums")
        with ui.grid(columns=2).classes("w-full gap-2"):
            best_metric = _metric("Best score")
            coverage_metric = _metric("Coverage")
            usable_metric = _metric("Usable")
            rejected_metric = _metric("Rejected")
        stats = ui.label().classes("text-xs lab-muted whitespace-pre-line")

        def cancel():
            from .worker import cancel as cancel_worker

            if cancel_worker(path):
                state["cancel_requested"] = True
                for button in cancel_buttons:
                    button.disable()
                ui.notify("Cancellation requested; the current Core call may finish first")
            else:
                ui.notify("This run is no longer active")

        cancel_button = action_button("Cancel run", role="danger", on_click=cancel).props(
            "outline no-caps"
        ).classes("w-full")
        cancel_buttons.append(cancel_button)

    canvases = {}
    canvas_status = {}
    canvas_selection = {}
    canvas_inspect = {}

    def canvas_view(name, mode):
        pane = workspace.main(name).classes("t01a-canvas-pane")
        with pane:
            with ui.row().classes("w-full items-center justify-between gap-2"):
                with ui.column().classes("gap-0 grow min-w-0"):
                    ui.label("Archive heatmap" if mode == "heatmap" else "Parallel coordinates").classes("t01a-section")
                    canvas_status[name] = ui.label("Preparing search…").classes("text-sm lab-muted")
                with ui.row().classes("items-center gap-1"):
                    ui.button(icon="remove", on_click=lambda: visual.camera("out")).props("flat dense").tooltip("Zoom out")
                    ui.button(icon="add", on_click=lambda: visual.camera("in")).props("flat dense").tooltip("Zoom in")
                    ui.button("Fit", icon="fit_screen", on_click=lambda: visual.camera("fit")).props("flat dense no-caps").tooltip("Reset the camera")
                    canvas_inspect[name] = action_button(
                        "Inspect selected", role="general", on_click=lambda: inspect_selected()
                    ).props("outline no-caps")
                    canvas_inspect[name].disable()
                    button = action_button("Cancel", role="danger", on_click=cancel).props("outline no-caps")
                    cancel_buttons.append(button)
            with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                with ui.row().classes("items-center gap-2"):
                    if mode == "heatmap":
                        ui.element("span").classes("t01a-empty-swatch")
                        ui.label("Empty").classes("t01a-note")
                        ui.separator().props("vertical")
                    ui.label("0").classes("t01a-note")
                    ui.element("span").classes("t01a-score-gradient")
                    ui.label("100").classes("t01a-note")
                    ui.label("Score").classes("t01a-note")
                ui.label(
                    "Wheel: zoom · drag: pan · click an occupied cell"
                    if mode == "heatmap" else
                    "Wheel: zoom · drag: pan · hover or click a candidate line"
                ).classes("t01a-note")
                canvas_selection[name] = ui.label("No elite selected").classes("text-sm lab-muted")
            visual = ArchiveCanvas(mode, select_cell)
            canvases[name] = visual
            ui.label(
                "Flat addresses preserve all descriptor combinations. At coarse zoom, a tile shows the maximum occupied score."
                if mode == "heatmap" else
                "One line per retained elite. Axes show actual descriptor values; line color represents its score."
            ).classes("t01a-note")

    # These callbacks are resolved when the browser interacts, after page setup.
    def inspect_selected():
        if selected_elite() is None:
            return
        details_switch.set_value("Candidates")
        workspace.select_view("Details")
        render_selected()

    # Canvas event handlers can be registered before the remaining widgets exist.
    def select_cell(cell):
        if not any(tuple(e["cell"]) == cell for e in state["manifest"].get("elites", [])):
            return
        state["selected"] = cell
        if workspace.active_view in canvases:
            render_canvas(workspace.active_view, state["manifest"])
        else:
            render_selected()

    canvas_view("Heatmap", "heatmap")
    canvas_view("Parallel", "parallel")

    with workspace.main("Details"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Search details").classes("t01a-section")
            details_switch = ui.toggle(["Candidates", "Replay", "Statistics"], value="Candidates").props("dense no-caps")
        detail_panes = {
            name: ui.column().classes("w-full min-w-0 gap-3")
            for name in ("Candidates", "Replay", "Statistics")
        }
        detail_panes["Replay"].set_visibility(False)
        detail_panes["Statistics"].set_visibility(False)

    with detail_panes["Candidates"]:
        with ui.element("div").classes("t01a-work-grid"):
            with ui.column().classes("t01a-panel"):
                with ui.row().classes("w-full items-center justify-between gap-1"):
                    ui.label("Current hint map").classes("font-semibold")
                    live_mode = ui.toggle(["Refined", "Raw"], value="Refined").props("dense no-caps")
                live_routes = ui.checkbox("Show routes").props("dense")
                live_info = ui.label("Waiting for the first evaluation").classes("text-sm lab-muted")
                live_plot = ui.plotly(candidate_map(None)).classes("t01a-plot")
            with ui.column().classes("t01a-panel"):
                with ui.row().classes("w-full items-center justify-between gap-1"):
                    ui.label("Selected elite").classes("font-semibold")
                    archive_mode = ui.toggle(["Refined", "Raw"], value="Refined").props("dense no-caps")
                archive_routes = ui.checkbox("Show routes").props("dense")
                archive_map = ui.plotly(candidate_map(None)).classes("t01a-plot")
                ui.label("Room hints · front is Y = 0 · dimensions in project units").classes("t01a-note")
        with ui.element("div").classes("t01a-split"):
            with ui.column().classes("t01a-panel"):
                ui.label("Candidate lifecycle").classes("font-semibold")
                lifecycle = ui.column().classes("w-full gap-2")
            with ui.column().classes("t01a-panel"):
                ui.label("Mutation lineage · latest committed batch").classes("font-semibold")
                lineage_info = ui.label().classes("t01a-note")
                lineage_plot = ui.plotly(lineage_figure([])).classes("w-full").style("height:380px")
                ui.label("Parent elites → offspring · blue: new cell · amber: replacement · grey: no improvement").classes("t01a-note")

    with workspace.context("Details"):
        ui.label("Selected elite").classes("t01a-section")
        selected_context = ui.label("No elite selected").classes("text-sm whitespace-pre-line")
        archive_info = ui.column().classes("w-full gap-2")
        with ui.row().classes("w-full items-center gap-1"):
            elite_id = ui.number("Evaluation ID", min=1, precision=0).props("outlined dense").classes("grow min-w-0")

            def inspect_id():
                elite = next((e for e in state["manifest"].get("elites", [])
                              if e["evaluation_id"] == elite_id.value), None)
                if elite is None:
                    ui.notify("No retained elite with that evaluation ID", type="warning")
                else:
                    select_cell(tuple(elite["cell"]))
                    details_switch.set_value("Candidates")

            ui.button(icon="search", on_click=inspect_id).props("flat dense").tooltip("Inspect a retained evaluation by ID")

        def download():
            try:
                from .export import export

                elite = selected_elite()
                if elite is None:
                    return
                ui.download(json.dumps(export(state["manifest"], elite), indent=2).encode(),
                            f"t01a-{elite['evaluation_id']}.json")
            except Exception as exc:
                ui.notify(str(exc), type="negative")

        export_button = action_button("Export hint map", icon="download", on_click=download).props(
            "outline no-caps"
        ).classes("w-full")
        export_button.disable()

    with detail_panes["Replay"]:
        ui.label("Evaluation replay").classes("t01a-section")
        replay_info = ui.label("No committed evaluations yet").classes("text-sm whitespace-pre-line")
        replay_slider = ui.slider(min=0, max=1, value=0, step=1).classes("w-full")
        with ui.row().classes("w-full items-center gap-2"):
            action_button("Previous", on_click=lambda: replay_slider.set_value(max(0, replay_slider.value - 1))).props("no-caps")
            play_button = action_button("Play", icon="play_arrow", on_click=lambda: toggle_play()).props("no-caps")
            action_button("Next", on_click=lambda: replay_slider.set_value(min(state["replay_max"], replay_slider.value + 1))).props("no-caps")
            speed = ui.select([0.5, 1, 2, 4], value=1, label="Speed").props("dense outlined").classes("w-24")
        with ui.element("div").classes("t01a-work-grid"):
            with ui.column().classes("t01a-panel"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Hint map").classes("font-semibold")
                    replay_mode = ui.toggle(["Refined", "Raw"], value="Refined").props("dense no-caps")
                replay_routes = ui.checkbox("Show routes").props("dense")
                replay_plot = ui.plotly(candidate_map(None)).classes("t01a-plot")
            with ui.column().classes("t01a-panel"):
                ui.label("Mutation origin & outcome").classes("font-semibold")
                replay_origin = ui.label().classes("t01a-note whitespace-pre-line")
                replay_lineage = ui.plotly(lineage_figure([])).classes("w-full").style("height:200px")

    with detail_panes["Statistics"]:
        ui.label("Search evolution").classes("t01a-section")
        with ui.element("div").classes("t01a-split"):
            with ui.column().classes("t01a-panel"):
                ui.label("Candidate quality (0–100)").classes("font-semibold")
                history_plot = ui.plotly(_chart("Candidate quality")).classes("t01a-history")
            with ui.column().classes("t01a-panel"):
                ui.label("Archive coverage").classes("font-semibold")
                coverage_plot = ui.plotly(_chart("Coverage")).classes("t01a-history")
            with ui.column().classes("t01a-panel"):
                ui.label("QD score (sum of elite scores)").classes("font-semibold")
                qd_plot = ui.plotly(_chart("QD score")).classes("t01a-history")
            with ui.column().classes("t01a-panel"):
                ui.label("Evaluation stage timings").classes("font-semibold")
                timings_plot = ui.plotly(_chart("Stage timings")).classes("t01a-history")
        with ui.element("div").classes("t01a-split"):
            with ui.column().classes("t01a-panel"):
                ui.label("Candidate lifecycle").classes("font-semibold")
                final_lifecycle = ui.column().classes("w-full gap-2")
            with ui.column().classes("t01a-panel"):
                ui.label("Run results").classes("font-semibold")
                summary = ui.label().classes("whitespace-pre-line text-sm")

    def update_plot(widget, fig):
        widget.figure = fig
        widget.update()

    def map_figure(record, mode, routes=False, title="Candidate"):
        raw = record.get("raw") or {}
        refined = record.get("refined") or {}
        candidate = raw if mode == "Raw" else refined
        fig = candidate_map(candidate, title=title)
        fig.update_layout(
            title=None, paper_bgcolor="#202020", plot_bgcolor="#191919",
            margin=dict(l=42, r=18, t=18, b=42), showlegend=False,
            uirevision=f"{title}-{mode}",
        )
        grid = candidate.get("grid") or {}
        xs, ys = grid.get("x_positions") or [], grid.get("y_positions") or []
        if xs and ys:
            pad = max(max(xs) - min(xs), max(ys) - min(ys)) * .04 or 1
            fig.update_xaxes(range=[min(xs) - pad, max(xs) + pad], constrain="domain",
                             title="X · units", showgrid=False)
            fig.update_yaxes(range=[min(ys) - pad, max(ys) + pad], constrain="domain",
                             title="Y · units", showgrid=False)
        for trace in fig.data:
            if trace.mode == "markers+text":
                trace.text = [str(trace.name).replace("attached_bathroom", "Attached bath").replace(
                    "living_room", "Living").replace("dining_room", "Dining").replace("_", " ").title()]
                trace.textfont = dict(size=11)
                trace.marker.size = 10
        if not candidate:
            fig.add_annotation(text=f"No {mode.lower()} hints recorded", x=.5, y=.5,
                               xref="paper", yref="paper", showarrow=False)
        if mode == "Refined" and raw and refined:
            kept = {(p["room_id"], p["hint_index"]) for p in refined.get("points", [])}
            removed = [
                p for p in raw.get("points", []) if (p["room_id"], p["hint_index"]) not in kept
            ]
            if removed:
                fig.add_scatter(
                    x=[p["x"] for p in removed],
                    y=[p["y"] for p in removed],
                    mode="markers",
                    name="Removed hints",
                    marker=dict(symbol="circle-open", size=14, color="#aeb9c4"),
                )
        if routes:
            result = (record.get("circulation") or {}).get("result") or {}
            for route in (result.get("final_circulation") or {}).get("routes", []):
                nodes = route.get("nodes", [])
                fig.add_scatter(
                    x=[p["x"] for p in nodes],
                    y=[p["y"] for p in nodes],
                    mode="lines",
                    name=route.get("rule_name", "Route"),
                    opacity=0.6,
                )
        return fig

    def selected_elite():
        return next(
            (e for e in state["manifest"].get("elites", [])
             if tuple(e["cell"]) == state["selected"]),
            None,
        )

    def ensure_selection():
        if selected_elite() is None:
            elites = state["manifest"].get("elites", [])
            state["selected"] = tuple(elites[0]["cell"]) if elites else None

    def render_selected():
        elite = selected_elite()
        data = state["manifest"]
        export_button.set_enabled(elite is not None)
        archive_info.clear()
        if elite is None:
            selected_context.set_text("No elite selected")
            update_plot(archive_map, map_figure({}, archive_mode.value, title="Selected elite"))
            return
        record = elite["record"]
        selected_context.set_text(
            f"Evaluation #{elite['evaluation_id']}\n{_cell_label(elite['cell'])}\n"
            f"Score {_score(elite['score'])} / 100"
        )
        with archive_info:
            m = elite["measures"]
            ui.label(f"Relative X: {m[0]:+.3f} · Y: {m[1]:+.3f}"
                     if data.get("relative_applicable", True) else "Relative position: N/A").classes("t01a-note")
            ui.label(f"Retained hallways: {int(m[2])}").classes("t01a-note")
            if record.get("source"):
                ui.label(f"Origin: {_title(record['source'])} · Batch {record.get('batch_id', '—')}").classes("t01a-note")
                if record.get("parent_evaluation_id") is not None:
                    ui.label(f"Parent: #{record['parent_evaluation_id']} · {_score(record.get('parent_score'))}").classes("t01a-note")
            evaluators = (record.get("scoring") or {}).get("evaluator_results", [])
            if evaluators:
                with ui.expansion("Evaluator scores").classes("w-full"):
                    for ev in evaluators:
                        with ui.row().classes("w-full items-center justify-between gap-2"):
                            ui.label(_title(ev["evaluator_key"])).classes("text-xs lab-muted")
                            ui.label(_score(ev.get("raw_score"))).classes("text-xs tabular-nums")
        update_plot(archive_map, map_figure(record, archive_mode.value, archive_routes.value, title="Selected elite"))

    def render_canvas(name, data):
        ensure_selection()
        elite = selected_elite()
        canvas_inspect[name].set_enabled(elite is not None)
        canvas_selection[name].set_text(
            f"Selected #{elite['evaluation_id']} · Score {_score(elite['score'])}"
            if elite else "No elite selected"
        )
        canvases[name].update(data, state["selected"])

    def render_live_candidate(current, *, force=False):
        data = state["manifest"]
        if data["status"] == "running" and current and current.get("evaluated", 0) >= data.get("evaluated", 0):
            row = current["record"]
        else:
            fallback_key = (data.get("evaluated"), data.get("status"))
            if force or state.get("fallback_key") != fallback_key:
                state["fallback_key"] = fallback_key
                try:
                    state["fallback_record"] = next(iter(deque(
                        islice(storage.observations(path), data.get("evaluated", 0)), maxlen=1
                    )), None)
                except (OSError, ValueError):
                    state["fallback_record"] = None
            row = state.get("fallback_record")
        if not row:
            return
        key = (row["evaluation_id"], data.get("evaluated"), data.get("status"),
               live_mode.value, live_routes.value)
        if not force and key == state.get("last_current"):
            return
        state["last_current"] = key
        batch_item = next((v for v in data.get("last_batch", [])
                           if v["evaluation_id"] == row["evaluation_id"]), None)
        outcome = (batch_item or row).get("outcome")
        if not outcome and row["evaluation_id"] > data.get("evaluated", 0):
            outcome = "pending archive"
        if not outcome:
            outcome = row.get("archive_event") or "evaluated"
        parent = row.get("parent_evaluation_id")
        origin = ("Random initialization" if row.get("source") == "random" else
                  f"Mutation from #{parent}" if parent is not None else "")
        live_info.set_text(
            f"#{row['evaluation_id']} · Score {_score(row.get('score'))} · {_title(outcome)}"
            + (f" · {origin}" if origin else "")
        )
        update_plot(live_plot, map_figure(row, live_mode.value, live_routes.value, title="Current candidate"))

    def render_live(data):
        ensure_selection()
        render_selected()
        render_lifecycle(lifecycle, data)
        rows = data.get("last_batch", [])
        lineage_info.set_text(
            f"Showing {min(len(rows), 24)} of {len(rows)} evaluated offspring / proposals"
            if rows else "Parent links are available for newly recorded batches."
        )
        lineage_plot.style(f"height:{max(180, min(650, len(rows) * 23 + 35))}px")
        update_plot(lineage_plot, lineage_figure(rows))

    def render_replay(*, reload=False):
        count = state["manifest"].get("evaluated", 0)
        state["replay_max"] = max(0, count - 1)
        replay_slider.props(f"max={max(1, state['replay_max'])}")
        replay_slider.set_enabled(count > 1)
        if not count:
            replay_info.set_text("No committed evaluations yet")
            return
        index = min(int(replay_slider.value), count - 1)
        if reload or state.get("replay_index") != index:
            try:
                state["replay_record"] = next(islice(storage.observations(path), index, None), None)
            except (OSError, ValueError):
                state["replay_record"] = None
            state["replay_index"] = index
        row = state["replay_record"]
        if row is None:
            replay_info.set_text("Evaluation record is not available yet")
            return
        outcome = row.get("outcome") or row.get("archive_event") or "unknown"
        replay_info.set_text(f"Evaluation #{row['evaluation_id']} · Score {_score(row.get('score'))} · {_title(outcome)}")
        if row.get("source"):
            parent = row.get("parent_evaluation_id")
            replay_origin.set_text(
                f"Batch {row.get('batch_id')} · {_title(row['source'])}\n"
                + (f"Parent #{parent} · Score {_score(row.get('parent_score'))}\n" if parent is not None else "")
                + f"Outcome: {_title(outcome)}"
            )
        else:
            replay_origin.set_text("Generation source and parent were not recorded in this older run.")
        update_plot(replay_plot, map_figure(row, replay_mode.value, replay_routes.value, title="Replay"))
        update_plot(replay_lineage, lineage_figure([row]))

    def render_statistics(data):
        history = data.get("history", [])
        update_plot(history_plot, _history_chart(history, ("best_score", "mean_score"), score=True))
        update_plot(coverage_plot, _history_chart(history, ("coverage",), coverage=True))
        update_plot(qd_plot, _history_chart(history, ("qd_score",)))
        timings = sorted((data.get("stage_timings") or {}).items(), key=lambda item: item[1])
        timing_fig = _chart("Stage timings")
        timing_fig.add_bar(x=[v for _, v in timings], y=[_title(k) for k, _ in timings],
                           orientation="h", marker_color="#75beff",
                           hovertemplate="%{y}: %{x:.2f} s<extra></extra>")
        timing_fig.update_xaxes(title="Total seconds")
        timing_fig.update_layout(margin=dict(l=100))
        update_plot(timings_plot, timing_fig)
        render_lifecycle(final_lifecycle, data)
        summary.set_text(
            f"Evaluated: {data['evaluated']:,} · Usable: {data['usable']:,}\n"
            f"Rejected: {data['rejected']:,} · Failed: {data.get('failed', 0)}\n"
            f"Interrupted: {data.get('interrupted', 0)} · Skipped: {data.get('skipped', 0)}\n"
            f"QD score: {_score(data.get('qd_score'))}\n"
            f"Archive capacity: {data.get('capacity', '—')} · Occupied: {len(data.get('elites', []))}"
            + (f"\nError: {data['error']}" if data.get("error") else "")
        )

    def refresh(*, force=False):
        try:
            data = storage.read(path)
        except (OSError, ValueError):
            return
        state["manifest"] = data
        active = data["status"] == "running"
        status.set_text(_title(data["status"]))
        status.classes(remove="text-green-300 text-red-300 text-blue-300 text-orange-300 lab-muted")
        status.classes(add={"completed": "text-green-300", "failed": "text-red-300",
                            "running": "text-blue-300", "cancelled": "text-orange-300",
                            "interrupted": "text-orange-300"}.get(data["status"], "lab-muted"))
        stop_reason.set_text(_title(data.get("stop_reason")) or
                             ("Preparing search" if not data.get("capacity") else ""))
        for button in cancel_buttons:
            button.set_visibility(active)
            button.set_enabled(active and not state["cancel_requested"])
        current = None
        if active or (workspace.active_view == "Details" and details_switch.value == "Candidates"):
            try:
                current = storage.read(path, name="current")
            except (OSError, ValueError, KeyError):
                pass
        live = current if active and current and current["evaluated"] >= data["evaluated"] else data
        elapsed = live.get("elapsed", 0)
        throughput = live["evaluated"] / elapsed if elapsed else 0
        budget = data["settings"]["evaluations"]
        seconds = data["settings"]["seconds"]
        evaluation_progress.set_value(min(1, live["evaluated"] / budget))
        time_progress.set_value(min(1, elapsed / seconds))
        evaluation_text.set_text(f"{live['evaluated']:,} / {budget:,}")
        time_text.set_text(f"{elapsed:.1f} / {seconds:g} s")
        best_metric.set_text(_score(data.get("best_score")))
        coverage_metric.set_text(f"{data['coverage']:.1%}" if data.get("coverage") is not None else "—")
        usable_metric.set_text(str(live["usable"]))
        rejected_metric.set_text(str(live["rejected"]))
        engine = "Legacy Optuna" if data["settings"].get("engine") == "optuna" else "MAP-Elites"
        stats.set_text(
            f"{engine} · Seed {data['settings']['seed']}\n"
            f"{throughput:.1f} evaluations/s · {_title(live.get('stage', data['status']))}\n"
            f"Archive: {len(data.get('elites', []))} / {data.get('capacity', '—')} cells"
        )
        key = (data.get("evaluated"), data.get("status"), data.get("batch_count"), data.get("capacity"))
        changed = key != state["last_key"]
        state["last_key"] = key
        view = workspace.active_view
        if view in canvases:
            canvas_status[view].set_text(
                f"{_title(data['status'])} · {live['evaluated']:,}/{budget:,} evaluations · "
                f"{len(data.get('elites', []))}/{data.get('capacity', '—')} occupied · "
                f"Best {_score(data.get('best_score'))} · {elapsed:.1f}s"
                + (f" · {_title(data.get('stop_reason'))}" if data.get("stop_reason") else "")
            )
            if changed or force:
                render_canvas(view, data)
        elif view == "Details":
            subview = details_switch.value
            if subview == "Candidates":
                render_live_candidate(current, force=force)
                if changed or force:
                    render_live(data)
            elif changed or force:
                ensure_selection()
                render_selected()
                if subview == "Replay":
                    render_replay(reload=True)
                else:
                    render_statistics(data)

    def toggle_play():
        state["playing"] = not state["playing"]
        play_button.set_text("Pause" if state["playing"] else "Play")

    def playback():
        if not state["playing"] or workspace.active_view != "Details" or details_switch.value != "Replay":
            return
        tick["elapsed"] += .25 * speed.value
        if tick["elapsed"] >= 1:
            tick["elapsed"] -= 1
            if replay_slider.value >= state["replay_max"]:
                state["playing"] = False
                play_button.set_text("Play")
            else:
                replay_slider.set_value(min(state["replay_max"], replay_slider.value + 1))

    def view_changed(name):
        state["playing"] = False
        play_button.set_text("Play")
        if name in canvases:
            root.classes(add="t01a-wide")
        else:
            root.classes(remove="t01a-wide")
        refresh(force=True)

    def detail_changed(event):
        state["playing"] = False
        play_button.set_text("Play")
        for name, pane in detail_panes.items():
            pane.set_visibility(name == event.value)
        if workspace.active_view == "Details":
            if ui.context.client.has_socket_connection:
                ui.run_javascript("window.dispatchEvent(new Event('resize'))")
            refresh(force=True)

    workspace.on_view_change = view_changed
    details_switch.on_value_change(detail_changed)
    live_mode.on_value_change(lambda _: refresh(force=True))
    live_routes.on_value_change(lambda _: refresh(force=True))
    archive_mode.on_value_change(lambda _: render_selected())
    archive_routes.on_value_change(lambda _: render_selected())
    replay_slider.on_value_change(lambda _: render_replay())
    replay_mode.on_value_change(lambda _: render_replay())
    replay_routes.on_value_change(lambda _: render_replay())
    tick = {"elapsed": 0.0}
    ui.timer(.25, playback)
    ui.timer(1.0, refresh)
    refresh(force=True)
