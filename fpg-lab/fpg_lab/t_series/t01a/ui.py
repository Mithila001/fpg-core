"""T01A setup and saved run workspace."""

from __future__ import annotations

import importlib.util
import json
import re

from nicegui import ui

from fpg_lab.database.serialization import row_document
from fpg_lab.services.common import FloorPlanTemplateService
from fpg_lab.ui.components import action_button, db_call, shell
from fpg_lab.ui.result_layout import ResultWorkspace
from fpg_lab.visualization.figures import figure

from . import storage
from .archive_canvas import ArchiveCanvas, install_canvas_script
from .config import Settings, descriptor_text
from .hint_replay import HintReplay
from .trial_profile import PROFILE_PATH, read_profile, split_profile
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
        .t01a-history { width: 100%; min-width: 0; height: 260px; }
        .t01a-run-row { width: 100%; padding: 8px 10px; border-bottom: 1px solid #3c3c3c;
            gap: 8px; align-items: center; justify-content: space-between; }
        .t01a-run-row:hover { background: #303030; }
        .t01a-view.t01a-wide .lab-result-grid { grid-template-columns:minmax(0,1fr); }
        .t01a-view.t01a-wide .lab-result-sidebar { display:none; }
        .t01a-view.t01a-wide .lab-result-main { overflow:hidden; scrollbar-gutter:auto; }
        .t01a-view .t01a-canvas-pane { height:100%; min-height:0; overflow:hidden; }
        .t01a-view .t01a-hint-pane { height:100%; min-height:0; overflow:hidden; gap:8px; }
        .t01a-replay-timeline { width:100%; flex:0 0 auto; min-height:28px; padding:0 8px;
            align-items:center; gap:12px; flex-wrap:nowrap; background:#202124;
            border:1px solid #414141; border-radius:5px; }
        .t01a-replay-timeline .q-slider { min-height:24px; margin:0; }
        .t01a-hint-layout { display:grid; grid-template-columns:minmax(0,1fr) clamp(290px,26vw,390px);
            width:100%; min-height:0; min-width:0; flex:1 1 0; gap:12px; }
        .t01a-hint-canvas, .t01a-hint-sidebar { min-width:0; min-height:0; height:100%;
            width:100%; padding:10px; border:1px solid #414141; border-radius:5px; background:#252526; }
        .t01a-hint-canvas { gap:8px; overflow:hidden; }
        .t01a-hint-sidebar { gap:8px; overflow-y:auto; overscroll-behavior:contain; flex-wrap:nowrap; }
        .t01a-hint-sidebar > * { flex-shrink:0; }
        .t01a-elite-summary { background:#202124; border:1px solid #414141; border-radius:5px;
            padding:10px; width:100%; gap:4px; }
        .t01a-view .lab-result-sidebar .lab-result-controls { gap:7px; }
        .t01a-view .lab-result-sidebar .lab-result-context { gap:8px; }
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
        templates = await db_call(
            runtime,
            lambda session: [
                row_document(r)
                for r in FloorPlanTemplateService(session).list(limit=500, offset=0)[0]
            ],
        )
    except Exception as exc:
        ui.label(str(exc)).classes("text-red-300")
        return
    with ui.element("div").classes("lab-setup-grid t01a-setup"):
        with ui.column().classes("lab-setup-main"):
            ui.label("Experiment input").classes("t01a-section")
            ui.label("Select a request template. T01A reads its own configuration at run start.").classes("t01a-note")
            ui.label(PROFILE_PATH.name).classes("font-mono text-sm")
            ui.label("Trial-local Phase 1 profile · shared Lab configurations are unchanged.").classes("t01a-note")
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
                    gbins = _field(ui.number("Garage bins", value=3, min=1, precision=0),
                        "Normalized horizontal garage position, left to right.")
                    verbins = _field(ui.number("Veranda bins", value=3, min=1, precision=0),
                        "Normalized horizontal veranda position, left to right.")
                    rbins = _field(ui.number("Room spread bins", value=3, min=1, precision=0),
                        "Mean pairwise distance between non-hallway room centroids, divided by the floor diagonal.")
                    sbins = _field(ui.number("Hallway spread bins", value=3, min=1, precision=0),
                        "Mean pairwise distance between retained hallway centroids, divided by the floor diagonal.")
                ui.label("Relative X/Y archive range: -0.5 to 0.5 (outer bins include tails). "
                         "New spatial ranges: 0 to 1. Hallway count layers are determined by preprocessing. "
                         "Unavailable dimensions collapse to one bin; archive limit: 10,000 cells.").classes("t01a-note")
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
            fields = {
                "template": template, "request": request, "evaluations": evaluations,
                "seconds": seconds, "seed": seed, "hbins": hbins, "vbins": vbins,
                "gbins": gbins, "verbins": verbins, "rbins": rbins, "sbins": sbins,
                "batch": batch, "csigma": csigma, "hsigma": hsigma,
                "diagnostics": diagnostics,
            }
            try:
                stored = await ui.run_javascript("JSON.parse(sessionStorage.getItem('fpg_t01a_setup') || '{}')")
                if isinstance(stored, dict):
                    for name, field in fields.items():
                        if name in stored and (name != "template" or stored[name] in field.options):
                            field.set_value(stored[name])
            except Exception:
                pass

            def remember_setup():
                values = {name: field.value for name, field in fields.items()}
                ui.run_javascript(f"sessionStorage.setItem('fpg_t01a_setup', {json.dumps(json.dumps(values))})")

            for field in fields.values():
                field.on_value_change(remember_setup)
            message = ui.label().classes("text-red-300")

            async def start():
                try:
                    from .worker import start as start_worker

                    profile = read_profile()
                    core_profile, _ = split_profile(profile)
                    runtime.codec.validate_for_flow(core_profile, "p01a")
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
                        garage_bins=int(gbins.value),
                        veranda_bins=int(verbins.value),
                        room_spread_bins=int(rbins.value),
                        hallway_spread_bins=int(sbins.value),
                        coordinate_sigma=float(csigma.value),
                        hallway_sigma=float(hsigma.value),
                        diagnostics=bool(diagnostics.value),
                    )
                    payload = json.loads(request.value)
                    from fpg_lab.inputs import FloorPlanRequest

                    FloorPlanRequest.model_validate(payload)
                    provenance = {
                        "profile_file": PROFILE_PATH.name,
                        "template_id": template.value,
                        "template_name": selected_template["name"] if selected_template else None,
                    }
                    path = start_worker(
                        payload,
                        profile,
                        settings,
                        provenance,
                    )
                    ui.navigate.to(f"/experiments/t01a/runs/{path.name}")
                except Exception as exc:
                    message.set_text(str(exc))

            button = action_button("Start search", role="main", icon="play_arrow", on_click=start).classes("w-full").props("no-caps")
            if not available or not templates:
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
        views=("Heatmap", "Parallel", "Hint Maps", "Details"),
        default="Heatmap",
    )
    root = ui.query(".nicegui-content")
    root.classes("t01a-view")
    state = {
        "manifest": manifest, "selected": None, "last_key": None,
        "cancel_requested": False, "sync_choice": False,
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
    choices = {}
    choice_options = {}
    selected_labels = {}
    inspect_buttons = {}
    best_buttons = {}

    def canvas_view(name, mode):
        pane = workspace.main(name).classes("t01a-canvas-pane")
        with pane:
            with ui.row().classes("w-full items-center justify-between gap-2"):
                with ui.column().classes("gap-0 grow min-w-0"):
                    ui.label("Archive heatmap" if mode == "heatmap" else "Parallel coordinates").classes("t01a-section")
                    canvas_status[name] = ui.label("Preparing archive…").classes("text-sm lab-muted")
                with ui.row().classes("items-center gap-1"):
                    ui.button(icon="remove", on_click=lambda: visual.camera("out")).props("flat dense").tooltip("Zoom out")
                    ui.button(icon="add", on_click=lambda: visual.camera("in")).props("flat dense").tooltip("Zoom in")
                    ui.button("Fit", icon="fit_screen", on_click=lambda: visual.camera("fit")).props("flat dense no-caps").tooltip("Reset the camera")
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
                ui.label("Wheel: zoom · drag: pan · click to select").classes("t01a-note")
            visual = ArchiveCanvas(mode, select_cell)
            canvases[name] = visual
            ui.label(
                "All archive addresses. Coarse tiles show the maximum occupied score."
                if mode == "heatmap" else
                "One line per retained elite, positioned by actual diversity values."
            ).classes("t01a-note")
        with workspace.context(name):
            ui.label("Retained candidates").classes("t01a-section")
            choices[name] = ui.select({}, label="Search evaluation ID or score", with_input=True).props(
                "outlined dense"
            ).classes("w-full")
            choice_options[name] = {}
            choices[name].on_value_change(lambda event, view=name: choose_elite(event.value, view))
            with ui.row().classes("w-full gap-2"):
                best_buttons[name] = action_button("Best elite", icon="star", role="general", on_click=select_best).props(
                    "outline dense no-caps"
                ).classes("grow")
                inspect_buttons[name] = action_button("Open hint map", icon="open_in_new", role="main", on_click=inspect_selected).props(
                    "dense no-caps"
                ).classes("grow")
            with ui.column().classes("t01a-elite-summary"):
                selected_labels[name] = ui.label("No elite selected").classes("text-sm whitespace-pre-line")
            if mode == "parallel":
                isolate = ui.checkbox("Isolate selected line", value=False).props("dense")
                isolate.tooltip("Hide other lines while inspecting the selected elite.")
                isolate.on_value_change(lambda _: render_canvas(name, state["manifest"]))
                return isolate
            ui.label("Zoom in to inspect individual archive cells and descriptor ranges.").classes("t01a-note")
            return None

    def selected_elite():
        return next((e for e in state["manifest"].get("elites", [])
                     if tuple(e["cell"]) == state["selected"]), None)

    def ensure_selection():
        if selected_elite() is None:
            elites = state["manifest"].get("elites", [])
            state["selected"] = tuple(elites[0]["cell"]) if elites else None

    def select_cell(cell):
        if not any(tuple(e["cell"]) == cell for e in state["manifest"].get("elites", [])):
            return
        state["selected"] = cell
        if workspace.active_view in canvases:
            render_canvas(workspace.active_view, state["manifest"])

    def choose_elite(evaluation_id, view):
        if state["sync_choice"] or workspace.active_view != view:
            return
        elite = next((e for e in state["manifest"].get("elites", [])
                      if e["evaluation_id"] == evaluation_id), None)
        if elite:
            select_cell(tuple(elite["cell"]))

    def select_best():
        elites = state["manifest"].get("elites") or []
        if elites:
            select_cell(tuple(max(elites, key=lambda e: e["score"])["cell"]))

    def inspect_selected():
        elite = selected_elite()
        if elite:
            workspace.select_view("Hint Maps")
            hint_replay.jump(elite["evaluation_id"])

    canvas_view("Heatmap", "heatmap")
    isolate_parallel = canvas_view("Parallel", "parallel")

    with workspace.main("Hint Maps").classes("t01a-hint-pane"):
        hint_replay = HintReplay(path, running=manifest["status"] == "running", on_cancel=cancel)
        cancel_buttons.append(hint_replay.cancel)

    with workspace.main("Details"):
        ui.label("Search activity").classes("t01a-section")
        with ui.element("div").classes("t01a-split"):
            with ui.column().classes("t01a-panel"):
                ui.label("Candidate lifecycle").classes("font-semibold")
                final_lifecycle = ui.column().classes("w-full gap-2")
            with ui.column().classes("t01a-panel"):
                ui.label("Mutation lineage · latest committed batch").classes("font-semibold")
                lineage_info = ui.label().classes("t01a-note")
                lineage_plot = ui.plotly(lineage_figure([])).classes("w-full").style("height:380px")
                ui.label("Parents → offspring · blue: new cell · amber: replacement · grey: no improvement").classes("t01a-note")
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
        with ui.column().classes("t01a-panel w-full"):
            ui.label("Run results").classes("font-semibold")
            summary = ui.label().classes("whitespace-pre-line text-sm")

    def update_plot(widget, fig):
        widget.figure = fig
        widget.update()

    def render_canvas(name, data):
        ensure_selection()
        elite = selected_elite()
        options = {
            e["evaluation_id"]: f"#{e['evaluation_id']} · {e['score']:.2f}"
            for e in sorted(data.get("elites", []), key=lambda e: (-e["score"], e["evaluation_id"]))
        }
        value = elite["evaluation_id"] if elite else None
        state["sync_choice"] = True
        try:
            if choice_options[name] != options:
                choices[name].set_options(options, value=value)
                choice_options[name] = options
            elif choices[name].value != value:
                choices[name].set_value(value)
        finally:
            state["sync_choice"] = False
        choices[name].set_enabled(bool(options))
        inspect_buttons[name].set_enabled(elite is not None)
        best_buttons[name].set_enabled(bool(options))
        if elite is None:
            selected_labels[name].set_text("No retained candidate yet")
        else:
            record = elite["record"]
            measures = record.get("measures") or {
                **dict(zip(("horizontal", "vertical", "hallway_count"), elite["measures"])),
                "relative_applicable": data.get("relative_applicable", True),
            }
            descriptors = "\n".join(f"{label}: {value}" for label, value in descriptor_text(measures))
            source = _title(record.get("source")) or "Source not recorded"
            if record.get("parent_evaluation_id") is not None:
                source += f" · Parent #{record['parent_evaluation_id']}"
            selected_labels[name].set_text(
                f"Evaluation #{value} · Score {_score(elite['score'])}\n"
                f"{_cell_label(elite['cell'])}\n{descriptors}\n{source}"
            )
        canvases[name].update(
            data, state["selected"],
            isolate=bool(name == "Parallel" and isolate_parallel.value),
        )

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
        rows = data.get("last_batch", [])
        lineage_info.set_text(
            f"Showing {min(len(rows), 24)} of {len(rows)} evaluated proposals"
            if rows else "Parent links are available for newly recorded batches."
        )
        lineage_plot.style(f"height:{max(180, min(650, len(rows) * 23 + 35))}px")
        update_plot(lineage_plot, lineage_figure(rows))
        summary.set_text(
            f"Evaluated: {data['evaluated']:,} · Usable: {data['usable']:,}\n"
            f"Rejected: {data['rejected']:,} · Failed: {data.get('failed', 0)}\n"
            f"Interrupted: {data.get('interrupted', 0)} · Skipped: {data.get('skipped', 0)}\n"
            f"QD score: {_score(data.get('qd_score'))}\n"
            f"Archive capacity: {data.get('capacity', '—')} · Occupied: {len(data.get('elites', []))}"
            + (f"\nCritical rejections: {data['critical_rejected']:,}"
               if "critical_rejected" in data else "")
            + (f"\nBest rejected critical score: {_score(data['best_rejected_critical_score'])}/100"
               if data.get("best_rejected_critical_score") is not None else "")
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
                            "interrupted": "text-orange-300",
                            "no_usable_candidate": "text-orange-300"}.get(data["status"], "lab-muted"))
        stop_reason.set_text(_title(data.get("stop_reason")) or
                             ("Preparing search" if not data.get("capacity") else ""))
        for button in cancel_buttons:
            button.set_visibility(active)
            button.set_enabled(active and not state["cancel_requested"])
        current = None
        if active:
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
        occupied = len(data.get("elites", []))
        critical_rejected = live.get("critical_rejected", data.get("critical_rejected"))
        best_rejected = live.get("best_rejected_critical_score", data.get("best_rejected_critical_score"))
        notes = []
        if critical_rejected is not None:
            notes.append(f"Critical rejections: {critical_rejected:,}")
        if best_rejected is not None:
            notes.append(f"Best rejected critical score: {_score(best_rejected)} / 100")
        if not occupied and live["rejected"] and not live["usable"]:
            notes.append("Searching for a candidate that passes all critical checks."
                         if active else "No candidate passed all required checks."
                         if not data.get("error") else "Search stopped with an error.")
            notes.append("Open Hint Maps to inspect rejected candidates.")
        stats.set_text(
            f"{engine} · Seed {data['settings']['seed']}\n"
            f"{throughput:.1f} evaluations/s · {_title(live.get('stage', data['status']))}\n"
            f"Archive: {occupied} / {data.get('capacity', '—')} cells"
            + ("\n" + "\n".join(notes) if notes else "")
        )
        key = (data.get("evaluated"), data.get("status"), data.get("batch_count"), data.get("capacity"))
        changed = key != state["last_key"]
        state["last_key"] = key
        view = workspace.active_view
        if view in canvases:
            dims = data.get("dimensions") or []
            canvas_status[view].set_text(
                f"{len(dims)} dimensions · {' × '.join(map(str, dims))} bins · "
                f"{len(data.get('elites', [])):,}/{data.get('capacity', '—')} occupied"
                if dims else "Preparing archive…"
            )
            if changed or force:
                render_canvas(view, data)
        elif view == "Hint Maps":
            hint_replay.refresh(data, current)
        elif changed or force:
            render_statistics(data)

    def playback():
        if workspace.active_view == "Hint Maps":
            hint_replay.tick()

    def view_changed(name):
        if name == "Hint Maps":
            root.classes(add="t01a-wide")
        else:
            root.classes(remove="t01a-wide")
            hint_replay.pause()
        refresh(force=True)

    workspace.on_view_change = view_changed
    ui.timer(.25, playback)
    ui.timer(1.0, refresh)
    refresh(force=True)
