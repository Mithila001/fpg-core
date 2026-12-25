"""Saved-result selection and browser viewer integration for V-01-A."""

import json
from dataclasses import replace
from pathlib import Path

from fpg_core.domain import RoomType
from fpg_core.floor_plan_quantities import DEFAULT_QUANTITIES_CONFIG
from fpg_core.floor_plan_scoring.evaluators.natural_ventilation import (
    DEFAULT_VENTILATION_ROOM_RULES,
    VentilationRoomRule,
)
from fpg_core.floor_plan_ventilation import OpeningCategory, VentilationScenario, WindDirection
from infrastructure.visualization.floor_plan import floor_plan_payload
from nicegui import run, ui

from experiments.p_series.p03a.export import export_stage
from experiments.p_series.p03a.openings import OPENING_STAGE
from experiments.p_series.p03a.storage import Store
from fpg_lab.ui.components import action_button
from fpg_lab.ui.result_layout import ResultWorkspace

from .labels import label_regions
from .quantities import calculate_case_quantities
from .quantity_payload import quantity_overlay_payload, quantity_payload
from .traffic import traffic_payload
from .ventilation import (
    NaturalVentilationScoringConfig,
    VentilationConfig,
    evaluate_saved_plan,
    room_name,
    saved_plan_available,
)
from .ventilation_payload import ventilation_overlay_payload
from .walls import wall_payload


def _stage_payload(record, case, stage):
    """Adapt one saved stage plan with the normal V-01-A geometry helpers."""
    name = str(case.get("name") or "Case")
    document = export_stage(record, case, stage)
    payload = floor_plan_payload(
        document["floor_plan"], document, name, "Saved P-03-A floor plan",
    )
    payload.update(wall_payload(document["floor_plan"], document["project_units_per_meter"]))
    payload["identity_redirects"] = document["floor_plan"].get("identity_redirects", {})
    room_types = {room["id"]: room["room_type"] for room in document["floor_plan"]["rooms"]}
    for room in payload.get("rooms", []):
        if room_types[room["id"]] != "hallway":
            room["label_layout"] = label_regions(room["ring"], payload["units"])
    return payload


def _replay_frames(record, case):
    """Prepare successful saved stage frames in their recorded order."""
    success_statuses = {"feasible", "optimal", "success"}
    frames = []
    for stage in case.get("stages") or []:
        result = ((stage.get("data") or {}).get("result") or {})
        plan = result.get("floor_plan")
        status = result.get("status")
        if (not isinstance(plan, dict) or not plan
                or (status and status not in success_statuses)
                or (stage.get("name") == OPENING_STAGE
                    and case.get("scoring_basis") == "geometry")):
            continue

        if stage.get("name") == "Post-process":
            details = (stage.get("data") or {}).get("details") or {}
            for execution in details.get("executions") or []:
                snapshot = execution.get("floor_plan_snapshot")
                if execution.get("status") != "changed" or not isinstance(snapshot, dict):
                    continue
                processor_id = str(execution.get("processor_id") or "Processor")
                processor_name = processor_id.replace("_", " ").title()
                processor_stage = {
                    "name": "Post-process",
                    "data": {"result": {"status": "success", "floor_plan": snapshot}},
                }
                try:
                    payload = _stage_payload(record, case, processor_stage)
                except (KeyError, TypeError, ValueError, AttributeError):
                    continue
                frames.append({
                    "kind": "processor", "name": processor_name,
                    "payload": payload, "traffic_eligible": False,
                })
        try:
            payload = _stage_payload(record, case, stage)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        frames.append({
            "kind": "stage", "name": str(stage.get("name") or "Stage"),
            "payload": payload, "traffic_eligible": False,
        })

    unique = []
    for frame in frames:
        payload = frame["payload"]
        geometry = {
            "boundary": payload.get("boundary"),
            "rooms": sorted(payload.get("rooms", []), key=lambda room: str(room["id"])),
            "openings": sorted(payload.get("openings", []), key=lambda opening: str(opening["id"])),
            "identity_redirects": payload.get("identity_redirects", {}),
            "wall_footprints": payload.get("wall_footprints"),
        }
        same = bool(unique and unique[-1]["_geometry"] == geometry)
        if same and frame["kind"] == "processor":
            continue
        if (same and frame["name"] == "Post-process"
                and unique[-1]["kind"] == "processor"):
            # Keep the processor label while retaining the authoritative final payload.
            frame = {**frame, "name": unique[-1]["name"] + " · Post-process complete",
                     "stage_name": "Post-process"}
            unique[-1] = {**frame, "_geometry": geometry}
        else:
            unique.append({**frame, "_geometry": geometry})
    for frame in unique:
        frame.pop("_geometry")
    return unique


def _case_payload(record, case):
    """Adapt the last successful saved stage, retaining openings when present."""
    frames = _replay_frames(record, case)
    return frames[-1]["payload"] if frames else None


def _register_assets(app):
    assets = Path(__file__).parent / "assets"
    three = assets / "node_modules" / "three" / "build" / "three.module.js"
    three_core = assets / "node_modules" / "three" / "build" / "three.core.js"
    controls = (assets / "node_modules" / "three" / "examples" / "jsm" / "controls"
                / "OrbitControls.js")
    viewer = Path(__file__).with_name("viewer.js")

    three_url = app.add_static_file(
        local_file=three, url_path="/v01a-assets/three.module.js",
    )
    app.add_static_file(
        local_file=three_core, url_path="/v01a-assets/three.core.js",
    )
    lines = assets / "node_modules" / "three" / "examples" / "jsm" / "lines"
    for module in ("Line2.js", "LineGeometry.js", "LineMaterial.js",
                   "LineSegments2.js", "LineSegmentsGeometry.js"):
        app.add_static_file(local_file=lines / module,
                            url_path=f"/v01a-assets/lines/{module}")
    controls_url = app.add_static_file(
        local_file=controls, url_path="/v01a-assets/OrbitControls.js",
    )
    viewer_url = app.add_static_file(
        local_file=viewer, url_path="/v01a-assets/viewer.js", max_cache_age=0,
    )

    # OrbitControls imports the bare `three` specifier. A NiceGUI import-map
    # override resolves it to the exact locally served Three.js module.
    from nicegui.dependencies import register_importmap_override

    register_importmap_override("three", three_url)
    return viewer_url, controls_url


def register_pages(*, standalone=False):
    from nicegui import app

    viewer_url, controls_url = _register_assets(app)

    @ui.page("/experiments/v01a")
    async def playground():
        store = Store()
        workspace = ResultWorkspace(
            "3D Floor Plan Visualization Playground",
            back_link="/",
            back_label="Back to experiments",
            views=("3D View",),
            with_shell=True,
        )

        ui.add_css("""
            .lab-result-sidebar:has(.v01a-fixed-controls) {
                gap: 8px; overflow: hidden;
            }
            .v01a-fixed-controls { flex: 0 0 auto; gap: 6px; }
            .v01a-visualization-context {
                flex: 1 1 0; min-height: 0; gap: 4px; overflow: hidden;
            }
            .v01a-visualization-context > .q-tabs { flex: 0 0 auto; }
            .v01a-tab-panels {
                width: 100%; flex: 1 1 0; min-height: 0;
                overflow-y: auto; background: transparent;
            }
            @media (max-height: 650px) {
                .lab-result-sidebar:has(.v01a-fixed-controls) { overflow-y: auto; }
                .v01a-visualization-context { flex: 1 0 100px; }
            }
            .v01a-layout { width: 100%; height: 100%; min-height: 0; }
            .v01a-viewport {
                position: relative; width: 100%; min-width: 0; min-height: 520px;
                flex: 1 1 auto; overflow: hidden; background: #1b1d22;
                border: 1px solid #414a57; border-radius: 5px;
            }
            .v01a-viewport canvas { display: block; width: 100%; height: 100%; }
            .v01a-status {
                position: absolute; top: 10px; left: 10px; z-index: 1;
                max-width: calc(100% - 20px); padding: 5px 8px;
                color: #c7d1df; background: #191b20dd; border-radius: 4px;
                pointer-events: none;
            }
            @media (max-width: 850px) {
                .v01a-viewport { min-height: 420px; }
            }
        """)

        with workspace.toolbar:
            with ui.row().classes("items-center gap-x-3 gap-y-1 flex-wrap"):
                toggles = {
                    key: ui.checkbox(label, value=True).props("dense").classes("text-sm")
                    for key, label in (
                        ("walls", "Walls"), ("colors", "Room colors"),
                        ("grid", "Grid"), ("edges", "Outlines"),
                        ("foundation", "Foundation"), ("labels", "Room labels"),
                    )
                }

        with workspace.main("3D View").classes("v01a-layout"):
            with ui.element("div").classes("v01a-viewport") as viewport:
                payload_status = ui.label("Starting viewer…").classes("v01a-status")
        with workspace.controls.classes("v01a-fixed-controls"):
            ui.label("Saved P-03-A result").classes("text-sm font-semibold")
            run_picker = ui.select({}, label="Run").props(
                "outlined dense clearable options-dense"
            ).classes("w-full")
            case_picker = ui.select({}, label="Case").props(
                "outlined dense clearable options-dense"
            ).classes("w-full")
            ui.separator()
            ui.label("Camera").classes("text-sm font-semibold")
            camera_picker = ui.radio(
                {"orthographic": "Orthographic", "perspective": "Perspective"},
                value="orthographic",
            ).props("dense inline").classes("w-full")
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                view_picker = ui.select(
                    {key: key.title() for key in ("isometric", "top", "front", "rear", "left", "right")},
                    value="isometric", label="View preset",
                ).props("outlined dense").classes("flex-1 min-w-0")
                reset_button = action_button("Reset", role="subtle", icon="refresh").props(
                    "dense no-caps"
                ).tooltip("Reset camera")
            height_label = ui.label("Wall cutaway: 1.0 m").classes("text-sm")
            height_slider = ui.slider(min=0, max=2.8, step=0.1, value=1.0).props("label").classes("w-full")
            result_status = ui.label("Loading saved runs…").classes(
                "text-xs whitespace-pre-wrap lab-muted"
            )

        ventilation_defaults = VentilationConfig()
        ventilation_scoring_defaults = NaturalVentilationScoringConfig()
        with workspace.context("3D View").classes("v01a-visualization-context"):
            with ui.tabs().props("dense align=left no-caps").classes("w-full") as tabs:
                evaluation_tab = ui.tab("Evaluation")
                traffic_tab = ui.tab("Traffic")
                replay_tab = ui.tab("Replay")
                quantities_tab = ui.tab("Quantities")
                ventilation_tab = ui.tab("Ventilation")
            with ui.tab_panels(tabs, value=evaluation_tab).classes("v01a-tab-panels"):
                with ui.tab_panel(evaluation_tab).classes("p-0"):
                    ui.label("No evaluation overlays available yet.").classes("text-sm lab-muted")
                with ui.tab_panel(traffic_tab).classes("p-0"):
                    traffic_message = ui.label("Select a saved case.").classes("text-xs lab-muted")
                    show_paths = ui.checkbox("Show walking paths", value=False).props("dense").classes("text-sm")
                    show_heatmap = ui.checkbox("Show traffic heatmap", value=False).props("dense").classes("text-sm")
                    with ui.column().classes("w-full gap-1") as heatmap_controls:
                        ui.label("Heatmap opacity").classes("text-xs")
                        heatmap_opacity = ui.slider(min=10, max=100, step=1, value=85).props("label").classes("w-full")
                        ui.label("Heat spread (m)").classes("text-xs")
                        heatmap_spread = ui.slider(min=0.1, max=0.8, step=0.1, value=0.3).props("label").classes("w-full")
                        with ui.column().classes("w-full gap-0") as heatmap_legend:
                            ui.element("div").classes("w-full rounded").style(
                                "height: 7px; background: linear-gradient(90deg, #3478B8, #35B5C4, #55C69A, #EFC34E, #D94B39)"
                            )
                            ui.label("Low traffic · High traffic").classes(
                                "w-full text-xs lab-muted text-center"
                            )
                    heatmap_controls.set_visibility(False)
                    route_picker = ui.select({"all": "All routes"}, value="all", label="Route").props(
                        "outlined dense options-dense"
                    ).classes("w-full")
                    color_picker = ui.select(
                        {"route": "Individual route", "score": "Evaluation score"},
                        value="route", label="Color by",
                    ).props("outlined dense options-dense").classes("w-full")
                    mute_rooms = ui.checkbox("Mute room colors", value=True).props("dense").classes("text-sm")
                    highlight_route = ui.checkbox("Highlight selected route", value=False).props("dense").classes("text-sm")
                    route_detail = ui.label().classes("text-xs lab-muted whitespace-pre-wrap")
                    with ui.column().classes("w-full gap-0") as score_legend:
                        ui.element("div").classes("w-full rounded").style(
                            "height: 5px; background: linear-gradient(90deg, #e45b5b, #e7bc4b, #55bd80)"
                        )
                        ui.label("0 poor · 50 fair · 100 strong").classes(
                            "w-full text-xs lab-muted text-center"
                        )
                    score_legend.set_visibility(False)
                    show_paths.set_enabled(False)
                    show_heatmap.set_enabled(False)
                    heatmap_opacity.set_enabled(False)
                    heatmap_spread.set_enabled(False)
                    route_picker.set_enabled(False)
                    color_picker.set_enabled(False)
                    mute_rooms.set_enabled(False)
                    highlight_route.set_enabled(False)
                with ui.tab_panel(replay_tab).classes("p-0"):
                    replay_stage_name = ui.label("Select a saved case.").classes(
                        "text-sm font-semibold"
                    )
                    replay_stage_position = ui.label("No usable stages").classes("text-xs lab-muted")
                    animate_replay = ui.checkbox(
                        "Animate transitions", value=True,
                    ).props("dense").classes("text-sm")
                    replay_timeline = ui.slider(
                        min=0, max=1, step=1, value=0,
                    ).props("label").classes("w-full")
                    replay_timeline.set_enabled(False)
                    with ui.row().classes("w-full items-center justify-center gap-1 flex-wrap"):
                        replay_first = action_button("First", role="subtle", icon="first_page").props(
                            "dense no-caps"
                        ).tooltip("First stage")
                        replay_previous = action_button("Previous", role="subtle", icon="skip_previous").props(
                            "dense no-caps"
                        ).tooltip("Previous stage")
                        replay_play = action_button("Play", role="subtle", icon="play_arrow").props(
                            "dense no-caps"
                        )
                        replay_pause = action_button("Pause", role="subtle", icon="pause").props(
                            "dense no-caps"
                        )
                        replay_next = action_button("Next", role="subtle", icon="skip_next").props(
                            "dense no-caps"
                        ).tooltip("Next stage")
                        replay_last = action_button("Last", role="subtle", icon="last_page").props(
                            "dense no-caps"
                        ).tooltip("Last stage")
                    replay_interval_label = ui.label("Playback interval: 1.5 s").classes("text-xs")
                    replay_interval = ui.slider(
                        min=0.5, max=5, step=0.5, value=1.5,
                    ).props("label").classes("w-full")
                    replay_interval.set_enabled(False)
                    replay_play.set_enabled(False)
                    replay_pause.set_enabled(False)
                    replay_first.set_enabled(False)
                    replay_previous.set_enabled(False)
                    replay_next.set_enabled(False)
                    replay_last.set_enabled(False)
                with ui.tab_panel(quantities_tab).classes("p-0"):
                    with ui.row().classes("w-full items-center justify-between gap-2"):
                        ui.label("Architectural quantities").classes("text-sm font-semibold")
                        with ui.button("Configure").props("flat dense no-caps icon=tune"):
                            with ui.menu() as quantity_menu:
                                quantity_group_buttons = {
                                    key: ui.menu_item(
                                        label,
                                        on_click=lambda *_, key=key: open_quantity_dialog(key),
                                    )
                                    for key, label in (
                                        ("geometry", "Building geometry"),
                                        ("openings", "Openings"),
                                        ("general_floor", "General floor tiles"),
                                        ("bathroom_floor", "Bathroom floor tiles"),
                                        ("bathroom_wall", "Bathroom wall tiles"),
                                        ("skirting", "Skirting"),
                                    )
                                }
                    quantity_status = ui.label("Select a completed saved case.").classes(
                        "text-xs whitespace-pre-wrap lab-muted"
                    )
                    with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                        quantity_visual_mode = ui.select(
                            {
                                "none": "None",
                                "floor_tiles": "Floor tile coverage",
                                "bathroom_wall_tiles": "Bathroom wall tiles",
                                "interior_paintable": "Interior paintable surfaces",
                                "exterior_paintable": "Exterior paintable surfaces",
                                "skirting": "Skirting",
                            },
                            value="none", label="Visualization",
                        ).props("outlined dense options-dense").classes("flex-1 min-w-0")
                        quantity_show_grid = ui.checkbox("Show tile grid", value=False).props(
                            "dense"
                        )
                    with ui.row().classes("items-center gap-3 flex-wrap") as quantity_legend:
                        quantity_legend_general = ui.label("■ General floor").style("color: #31aaa6")
                        quantity_legend_bathroom = ui.label("■ Bathroom floor").style("color: #aa7acb")
                        quantity_legend_wall = ui.label("■ Bathroom wall tiles").style("color: #e7ae50")
                        quantity_legend_interior = ui.label("■ Interior paintable").style("color: #5c9bd0")
                        quantity_legend_exterior = ui.label("■ Exterior paintable").style("color: #e27e55")
                        quantity_legend_skirting = ui.label("■ Skirting").style("color: #a9be59")
                    quantity_overlay_note = ui.label(
                        "Tile grid is illustrative; tile counts come from Core."
                    ).classes("text-[11px] lab-muted")
                    quantity_show_grid.set_visibility(False)
                    quantity_legend.set_visibility(False)
                    quantity_overlay_note.set_visibility(False)

                    quantity_values = {}
                    quantity_tables = {}
                    quantity_rows = {}

                    def quantity_row(parent, key, label):
                        with ui.row().classes("w-full items-baseline justify-between gap-4") as row:
                            ui.label(label).classes("text-xs lab-muted")
                            value = ui.label("—").classes(
                                "text-xs font-medium text-right tabular-nums"
                            )
                        quantity_values[key] = value
                        quantity_rows[key] = row

                    def quantity_table(parent, key, columns):
                        table = ui.table(columns=columns, rows=[], row_key="id").props(
                            "dense flat bordered hide-pagination"
                        ).classes("w-full text-xs")
                        quantity_tables[key] = table

                    with ui.expansion("Floor areas", icon="square_foot").classes("w-full") as area_group:
                        with ui.column().classes("w-full gap-1"):
                            for key, label in (
                                ("original_area", "Original occupied"),
                                ("gross_footprint", "Gross physical footprint"),
                                ("wall_footprint", "Floor-level wall footprint"),
                                ("net_area", "Net usable floor area"),
                            ):
                                quantity_row(area_group, key, label)
                            quantity_table(area_group, "room_areas", [
                                {"name": "room", "label": "Room", "field": "room", "align": "left"},
                                {"name": "area", "label": "Net m²", "field": "area", "align": "right"},
                            ])
                    quantity_result_groups = {"area": area_group}

                    for key, title in (
                        ("general_floor", "General floor tiles"),
                        ("bathroom_floor", "Bathroom floor tiles"),
                        ("bathroom_wall", "Bathroom wall tiles"),
                    ):
                        with ui.expansion(title, icon="grid_on").classes("w-full") as group:
                            with ui.column().classes("w-full gap-1"):
                                for field, label in (
                                    ("net", "Net coverage"),
                                    ("required_area", "Coverage incl. wastage"),
                                    ("gross", "Gross coverage"),
                                    ("deduction", "Opening deductions"),
                                    ("dimensions", "Tile dimensions"),
                                    ("height", "Tiling height"),
                                    ("minimum", "Minimum tile count"),
                                    ("purchase", "Purchase quantity"),
                                    ("wastage", "Wastage"),
                                ):
                                    quantity_row(group, f"{key}_{field}", label)
                        quantity_result_groups[key] = group

                    with ui.expansion("Wall surfaces", icon="wallpaper").classes("w-full") as wall_group:
                        with ui.column().classes("w-full gap-1"):
                            for key, label in (
                                ("interior_gross", "Interior gross"),
                                ("interior_deduction", "Interior opening deductions"),
                                ("interior_net", "Interior net"),
                                ("exterior_gross", "Exterior gross"),
                                ("exterior_deduction", "Exterior opening deductions"),
                                ("exterior_net", "Exterior net"),
                                ("paintable_interior", "Paintable interior"),
                                ("paintable_exterior", "Paintable exterior"),
                            ):
                                quantity_row(wall_group, key, label)
                    quantity_result_groups["walls"] = wall_group

                    with ui.expansion("Doors and windows", icon="door_front").classes("w-full") as opening_group:
                        with ui.column().classes("w-full gap-1"):
                            quantity_table(opening_group, "openings", [
                                {"name": "category", "label": "Category", "field": "category", "align": "left"},
                                {"name": "size", "label": "W × H m", "field": "size", "align": "right"},
                                {"name": "sill", "label": "Sill m", "field": "sill", "align": "right"},
                                {"name": "count", "label": "Count", "field": "count", "align": "right"},
                            ])
                    quantity_result_groups["openings"] = opening_group

                    with ui.expansion("Skirting", icon="straighten").classes("w-full") as skirting_group:
                        with ui.column().classes("w-full gap-1"):
                            for key, label in (
                                ("skirting_gross", "Gross eligible"),
                                ("skirting_deduction", "Opening deductions"),
                                ("skirting_net", "Net required"),
                                ("skirting_purchase", "Including wastage"),
                                ("skirting_net_ft", "Net linear feet"),
                                ("skirting_purchase_ft", "Purchase linear feet"),
                            ):
                                quantity_row(skirting_group, key, label)
                    quantity_result_groups["skirting"] = skirting_group

                with ui.tab_panel(ventilation_tab).classes("p-0"):
                    with ui.row().classes("w-full items-end gap-2 flex-wrap"):
                        ventilation_scenario = ui.select(
                            {"normal_use": "Normal Use", "open_house": "Open House"},
                            value=ventilation_defaults.scenario.value, label="Opening scenario",
                        ).props("outlined dense options-dense").classes("w-40")
                        ventilation_wind_speed = ui.number(
                            "Reference wind (m/s)", value=ventilation_defaults.reference_wind_speed_mps, min=0, step=0.1,
                        ).props("outlined dense").classes("w-36")
                        ventilation_ceiling = ui.number(
                            "Ceiling height (m)", value=ventilation_defaults.ceiling_height_m, min=0.1, step=0.1,
                        ).props("outlined dense").classes("w-36")
                        ventilation_evaluate = action_button(
                            "Evaluate Ventilation", role="main", icon="air",
                        ).props("no-caps")
                        ventilation_evaluate.set_enabled(False)
                    ventilation_status = ui.label(
                        "Select a completed saved case, then evaluate ventilation."
                    ).classes("text-xs whitespace-pre-wrap lab-muted")
                    with ui.expansion("Physical assumptions", icon="tune").classes("w-full"):
                        with ui.row().classes("w-full items-end gap-2 flex-wrap"):
                            vent_door_height = ui.number("Door height (m)", value=ventilation_defaults.standard_door_height_m, min=0.1, step=0.1)
                            vent_window_height = ui.number("Window height (m)", value=ventilation_defaults.general_window_height_m, min=0.1, step=0.1)
                            vent_bath_window_height = ui.number("Bathroom window (m)", value=ventilation_defaults.bathroom_window_height_m, min=0.1, step=0.1)
                            vent_hallway_length = ui.number("Hallway section length (m)", value=None, min=0.1, step=0.1)
                            vent_pressure_front = ui.number("Wind-facing pressure", value=ventilation_defaults.wind_facing_pressure_coefficient, step=0.05)
                            vent_pressure_side = ui.number("Side pressure", value=ventilation_defaults.side_facing_pressure_coefficient, step=0.05)
                            vent_pressure_back = ui.number("Opposite pressure", value=ventilation_defaults.opposite_facing_pressure_coefficient, step=0.05)
                            vent_passage_friction = ui.number("Hallway friction", value=ventilation_defaults.passage_resistance.coefficient, min=0.001, step=0.01)
                            vent_passage_bends = ui.number("Hallway bend factor", value=ventilation_defaults.passage_resistance.bend_coefficient, min=0, step=0.1)
                            vent_open_garage_height = ui.number("Garage opening height (m)", value=ventilation_defaults.open_garage_entrance_height_m, min=0.1, step=0.1)
                            vent_cased_height = ui.number("Cased opening height (m)", value=ventilation_defaults.cased_opening_height_m, min=0.1, step=0.1)
                            vent_availability_inputs = {}
                            vent_discharge_inputs = {}
                            base_physical = ventilation_defaults
                            for category, normal, open_house in base_physical.availability:
                                label = category.value.replace("_", " ").title()
                                with ui.row().classes("items-center gap-1"):
                                    ui.label(label).classes("text-xs w-40")
                                    normal_input = ui.number("Normal", value=normal, min=0, max=1, step=0.05).props("dense outlined").classes("w-24")
                                    open_input = ui.number("Open house", value=open_house, min=0, max=1, step=0.05).props("dense outlined").classes("w-24")
                                    coefficient = ui.number("Cd", value=base_physical.discharge_coefficient(category) if category not in (OpeningCategory.VIRTUAL_HALLWAY_PASSAGE,) else 0.65, min=0.01, max=1, step=0.05).props("dense outlined").classes("w-20")
                                vent_availability_inputs[category] = (normal_input, open_input)
                                if category is not OpeningCategory.VIRTUAL_HALLWAY_PASSAGE:
                                    vent_discharge_inputs[category] = coefficient
                            vent_wind_weights = {
                                direction: ui.number(
                                    direction.name.replace("_", " ").title(),
                                    value=dict(base_physical.wind_direction_weights)[direction],
                                    min=0, max=1, step=0.025,
                                ).props("dense outlined").classes("w-28")
                                for direction in WindDirection
                            }
                            vent_reset = action_button("Reset physical defaults", role="subtle", icon="refresh").props("dense no-caps")
                    with ui.expansion("Architectural scoring", icon="rule").classes("w-full"):
                        ventilation_rules = ui.table(
                            columns=[
                                {"name": "type", "label": "Room type", "field": "type", "align": "left"},
                                {"name": "eligible", "label": "Eligible", "field": "eligible", "align": "center"},
                                {"name": "target", "label": "Target ACH", "field": "target", "align": "right"},
                                {"name": "importance", "label": "Importance", "field": "importance", "align": "right"},
                            ], rows=[], row_key="type",
                        ).props("dense flat bordered hide-pagination").classes("w-full")
                        with ui.row().classes("w-full items-end gap-2 flex-wrap"):
                            vent_reliability = ui.number("Reliability threshold", value=ventilation_scoring_defaults.reliability_threshold, min=0, max=1, step=0.05)
                            vent_mean_weight = ui.number("Directional mean weight", value=ventilation_scoring_defaults.mean_directional_score_weight, min=0, max=1, step=0.05)
                            vent_worst_weight = ui.number("Worst direction weight", value=ventilation_scoring_defaults.worst_direction_score_weight, min=0, max=1, step=0.05)
                            vent_reliable_weight = ui.number("Reliability weight", value=ventilation_scoring_defaults.reliability_score_weight, min=0, max=1, step=0.05)
                            vent_room_mean_weight = ui.number("Room mean weight", value=ventilation_scoring_defaults.weighted_room_mean_weight, min=0, max=1, step=0.05)
                            vent_weakest_weight = ui.number("Weakest room weight", value=ventilation_scoring_defaults.weakest_room_weight, min=0, max=1, step=0.05)
                            vent_insufficient_threshold = ui.number("Insufficient renewal threshold", value=ventilation_scoring_defaults.insufficient_renewal_score_threshold, min=0, max=100, step=1)
                            vent_source_threshold = ui.number("Upstream source fraction", value=ventilation_scoring_defaults.source_attribution_fraction_threshold, min=0, max=1, step=0.05)
                            vent_scoring_reset = action_button("Reset scoring defaults", role="subtle", icon="refresh").props("dense no-caps")
                    with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                        ventilation_direction = ui.select(
                            {"all": "All directions", **{direction.value: direction.name.replace("_", " ").title() for direction in WindDirection}},
                            value="all", label="Inspection direction",
                        ).props("outlined dense options-dense").classes("w-48")
                        ventilation_room_picker = ui.select({}, label="Selected room").props(
                            "outlined dense options-dense clearable"
                        ).classes("flex-1 min-w-0")
                        ventilation_metric = ui.select(
                            {
                                "overall_score": "Overall room score",
                                "directional_score": "Directional score",
                                "worst_direction_score": "Worst direction score",
                                "directional_reliability": "Directional reliability",
                                "age_based_ach": "Age-based ACH",
                                "mean_air_age_s": "Mean air age",
                                "total_ach": "Total ACH",
                                "direct_outdoor_ach": "Direct outdoor ACH",
                            },
                            value="age_based_ach", label="Visualization metric",
                        ).props("outlined dense options-dense").classes("w-52")
                        ventilation_section_picker = ui.select({}, label="Hallway section").props(
                            "outlined dense options-dense clearable"
                        ).classes("w-44")
                        ventilation_section_picker.set_visibility(False)
                    ui.label("Wind directions are building-relative; geographic orientation is not verified.").classes("text-[11px] lab-muted")
                    with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                        ventilation_show_volumes = ui.checkbox("Show volumes", value=True).props("dense")
                        ventilation_show_flows = ui.checkbox("Show airflow arrows", value=True).props("dense")
                        ventilation_show_wind = ui.checkbox("Show wind direction", value=True).props("dense")
                        ventilation_show_labels = ui.checkbox("Show metric labels", value=False).props("dense")
                    with ui.expansion("Visualization appearance", icon="tune").classes("w-full"):
                        with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                            ventilation_opacity = ui.slider(min=0.1, max=0.85, step=0.05, value=0.72).props("label").classes("w-40")
                            ui.label("Volume opacity").classes("text-xs")
                            ventilation_follow_wall = ui.checkbox("Follow wall cutaway", value=True).props("dense")
                            ventilation_height = ui.slider(
                                min=0.5, max=ventilation_defaults.ceiling_height_m,
                                step=0.1, value=ventilation_defaults.ceiling_height_m,
                            ).props("label").classes("w-48")
                            ventilation_height.bind_enabled_from(ventilation_follow_wall, "value", backward=lambda value: not value)
                            ui.label("Visualization height (m)").classes("text-xs")
                            ventilation_arrow_scale = ui.slider(min=0.5, max=2.5, step=0.1, value=1.0).props("label").classes("w-40")
                            ui.label("Arrow thickness").classes("text-xs")
                            ventilation_min_flow = ui.number("Minimum displayed flow (m³/s)", value=0.0001, min=0, step=0.0001).props("outlined dense").classes("w-48")
                    ventilation_legend = ui.label("Ventilation overlay is ready when an evaluation is available.").classes("text-xs lab-muted")
                    ventilation_colorbar = ui.element("div").classes("w-full rounded").style(
                        "height: 8px; background: linear-gradient(90deg, #d83b3b, #ef8b35, #e6cf48, #8acb42, #26b957)"
                    )
                    ventilation_summary = ui.label("No ventilation analysis available.").classes(
                        "text-sm whitespace-pre-wrap"
                    )
                    ventilation_room_table = ui.table(
                        columns=[
                            {"name": "room", "label": "Room", "field": "room", "align": "left"},
                            {"name": "type", "label": "Type", "field": "type"},
                            {"name": "score", "label": "Score", "field": "score", "align": "right"},
                            {"name": "ach", "label": "Mean ACH", "field": "ach", "align": "right"},
                            {"name": "target", "label": "Target", "field": "target", "align": "right"},
                            {"name": "worst", "label": "Worst", "field": "worst", "align": "right"},
                            {"name": "reliability", "label": "Reliability", "field": "reliability", "align": "right"},
                            {"name": "status", "label": "Status", "field": "status"},
                        ], rows=[], row_key="id", selection="single",
                    ).props("dense flat bordered hide-pagination").classes("w-full")
                    vent_rule_inputs = {}
                    with ui.row().classes("w-full gap-2 flex-wrap"):
                        for rule in DEFAULT_VENTILATION_ROOM_RULES:
                            with ui.row().classes("items-center gap-1"):
                                ui.label(rule.room_type.value.replace("_", " ").title()).classes("text-xs w-28")
                                eligible = ui.checkbox(value=rule.eligible).props("dense")
                                target = ui.number(value=rule.target_age_based_ach, min=0.1, step=0.5).props("dense outlined").classes("w-24")
                                importance = ui.number(value=rule.importance_weight, min=0.1, step=0.1).props("dense outlined").classes("w-24")
                            vent_rule_inputs[rule.room_type] = (eligible, target, importance)
                    ventilation_details = ui.label("Select a room to inspect directional metrics.").classes(
                        "text-xs whitespace-pre-wrap lab-muted"
                    )
                    ventilation_flow_detail = ui.label("").classes("text-xs whitespace-pre-wrap lab-muted")
                    ventilation_direction_table = ui.table(
                        columns=[
                            {"name": "direction", "label": "Direction", "field": "direction", "align": "left"},
                            {"name": "score", "label": "Score", "field": "score", "align": "right"},
                            {"name": "age", "label": "Age ACH", "field": "age", "align": "right"},
                            {"name": "total", "label": "Total ACH", "field": "total", "align": "right"},
                            {"name": "outdoor", "label": "Outdoor ACH", "field": "outdoor", "align": "right"},
                            {"name": "age_s", "label": "Air age (s)", "field": "age_s", "align": "right"},
                            {"name": "flow", "label": "In / out m³/s", "field": "flow", "align": "right"},
                            {"name": "direct_in", "label": "Outdoor inflow m³/s", "field": "direct_in", "align": "right"},
                            {"name": "reliable", "label": "Meets threshold", "field": "reliable"},
                            {"name": "status", "label": "Status", "field": "status"},
                        ], rows=[], row_key="direction",
                    ).props("dense flat bordered hide-pagination").classes("w-full")
                    ventilation_hallway_table = ui.table(
                        columns=[
                            {"name": "section", "label": "Hallway section", "field": "section", "align": "left"},
                            {"name": "direction", "label": "Direction", "field": "direction"},
                            {"name": "age", "label": "Age ACH", "field": "age", "align": "right"},
                            {"name": "total", "label": "Total ACH", "field": "total", "align": "right"},
                            {"name": "flow", "label": "In / out m³/s", "field": "flow", "align": "right"},
                            {"name": "status", "label": "Status", "field": "status"},
                        ], rows=[], row_key="section",
                    ).props("dense flat bordered hide-pagination").classes("w-full")
                    ventilation_findings = ui.label("").classes("text-xs whitespace-pre-wrap")


        quantity_fields = {
            "geometry": (
                (("wall_thickness",), "Uniform wall thickness", "project_mm"),
                (("wall_height",), "Physical wall height", "metre_mm"),
            ),
            "openings": (
                (("door_height",), "Door height", "metre_mm"),
                (("cased_opening_height",), "Cased opening height", "metre_mm"),
                (("window_height",), "General window height", "metre_mm"),
                (("window_sill_height",), "General window sill", "metre_mm"),
                (("bathroom_window_height",), "Bathroom window height", "metre_mm"),
                (("bathroom_window_sill_height",), "Bathroom window sill", "metre_mm"),
            ),
            "general_floor": (
                (("general_floor_tiles", "width"), "Tile width", "project_mm"),
                (("general_floor_tiles", "length"), "Tile length", "project_mm"),
                (("general_floor_tile_wastage",), "Wastage", "percent"),
            ),
            "bathroom_floor": (
                (("bathroom_floor_tiles", "width"), "Tile width", "project_mm"),
                (("bathroom_floor_tiles", "length"), "Tile length", "project_mm"),
                (("bathroom_floor_tile_wastage",), "Wastage", "percent"),
            ),
            "bathroom_wall": (
                (("bathroom_wall_tiles", "width"), "Tile width", "project_mm"),
                (("bathroom_wall_tiles", "length"), "Tile length", "project_mm"),
                (("bathroom_tiling_height",), "Tiling height", "metre_mm"),
                (("bathroom_wall_tile_wastage",), "Wastage", "percent"),
            ),
            "skirting": ((("skirting_wastage",), "Wastage", "percent"),),
        }

        def config_value(config, path):
            value = config
            for part in path:
                value = getattr(value, part)
            return value

        def display_value(value, unit):
            factor = {"project_mm": 100, "metre_mm": 1000, "percent": 100}[unit]
            return value * factor

        def config_value_from_display(value, unit):
            factor = {"project_mm": 100, "metre_mm": 1000, "percent": 100}[unit]
            return value / factor

        quantity_config = {"value": DEFAULT_QUANTITIES_CONFIG}
        quantity_dialogs = {}
        quantity_dialog_bases = {}
        quantity_dialog_fields = {}

        group_labels = {
            "geometry": "Building geometry",
            "openings": "Openings",
            "general_floor": "General floor tiles",
            "bathroom_floor": "Bathroom floor tiles",
            "bathroom_wall": "Bathroom wall tiles",
            "skirting": "Skirting",
        }
        for group_key, fields in quantity_fields.items():
            with ui.dialog().props("persistent") as dialog, ui.card().classes("w-[26rem] max-w-full"):
                ui.label(group_labels[group_key]).classes("text-base font-semibold")
                error = ui.label().classes("text-xs text-rose-300 whitespace-pre-wrap")
                controls = []
                for path, label, unit in fields:
                    suffix = "%" if unit == "percent" else "mm"
                    control = ui.number(label).props(
                        f'outlined dense suffix="{suffix}"'
                    ).classes("w-full")
                    controls.append((path, unit, control))
                with ui.row().classes("w-full justify-between flex-wrap"):
                    action_button("Reset group", role="subtle").props("dense no-caps").on_click(
                        lambda *_, key=group_key: reset_quantity_group(key)
                    )
                    action_button("Reset all", role="subtle").props("dense no-caps").on_click(
                        lambda *_, key=group_key: reset_all_quantity_settings(key)
                    )
                with ui.row().classes("w-full justify-end"):
                    action_button("Cancel", role="subtle", on_click=dialog.close).props(
                        "dense no-caps"
                    )
                    action_button("Apply", role="main").props("dense no-caps").on_click(
                        lambda *_, key=group_key: apply_quantity_settings(key)
                    )
            quantity_dialogs[group_key] = (dialog, error)
            quantity_dialog_fields[group_key] = controls

        def fill_quantity_dialog(key, config):
            for path, unit, control in quantity_dialog_fields[key]:
                control.value = display_value(config_value(config, path), unit)
                control.update()

        def open_quantity_dialog(key):
            quantity_dialog_bases[key] = quantity_config["value"]
            quantity_dialogs[key][1].set_text("")
            fill_quantity_dialog(key, quantity_config["value"])
            quantity_dialogs[key][0].open()

        def reset_quantity_group(key):
            for path, unit, control in quantity_dialog_fields[key]:
                control.value = display_value(config_value(DEFAULT_QUANTITIES_CONFIG, path), unit)
                control.update()

        def reset_all_quantity_settings(key):
            quantity_dialog_bases[key] = DEFAULT_QUANTITIES_CONFIG
            fill_quantity_dialog(key, DEFAULT_QUANTITIES_CONFIG)

        async def apply_quantity_settings(key):
            candidate = quantity_dialog_bases[key]
            try:
                updates = {}
                nested_updates = {}
                for path, unit, control in quantity_dialog_fields[key]:
                    if control.value is None:
                        raise ValueError(f"{group_labels[key]} values are required")
                    value = config_value_from_display(float(control.value), unit)
                    if len(path) == 1:
                        updates[path[0]] = value
                    else:
                        nested_updates.setdefault(path[0], {})[path[1]] = value
                for parent, values in nested_updates.items():
                    updates[parent] = replace(getattr(candidate, parent), **values)
                candidate = replace(candidate, **updates)
            except (TypeError, ValueError) as exc:
                quantity_dialogs[key][1].set_text(str(exc))
                return
            quantity_config["value"] = candidate
            quantity_dialogs[key][0].close()
            if active_context_tab.get("value") == "Quantities":
                await refresh_quantities()

        record = None
        load_generation = 0
        current_traffic = {"available": False, "routes": []}
        replay_frames = []
        replay_index = 0
        replay_traffic_allowed = False
        replay_selection_generation = 0
        replay_transition_pending = False
        replay_timer = None
        active_context_tab = {"value": "Evaluation"}
        viewer_payload_version = 0
        quantity_overlay_version = 0
        quantity_cache = {
            "key": None, "result": None, "pending_key": None,
            "geometry_key": None, "overlay_key": None, "generation": 0,
        }
        ventilation_cache = {}
        ventilation_generation = 0
        ventilation_result = {"evaluation": None, "plan": None, "key": None}
        ventilation_overlay_version = 0
        ventilation_appearance_version = 0
        ventilation_selected_section_id = None

        def invalidate_ventilation_result(message):
            nonlocal ventilation_generation, ventilation_selected_section_id, ventilation_overlay_version
            ventilation_generation += 1
            ventilation_overlay_version += 1
            ventilation_selected_section_id = None
            ventilation_result.update(evaluation=None, plan=None, key=None)
            ventilation_summary.set_text(message)
            ventilation_room_table.rows = []
            ventilation_room_table.update()
            ventilation_direction_table.rows = []
            ventilation_direction_table.update()
            ventilation_hallway_table.rows = []
            ventilation_hallway_table.update()
            ventilation_findings.set_text("")
            ventilation_flow_detail.set_text("")
            ventilation_details.set_text("Select a room to inspect directional metrics.")
            ventilation_room_picker.options = {}
            ventilation_room_picker.value = None
            ventilation_room_picker.update()
            ventilation_section_picker.options = {}
            ventilation_section_picker.value = None
            ventilation_section_picker.set_visibility(False)
            ventilation_section_picker.update()

        def update_ventilation_availability():
            available = False
            if record is not None and isinstance(case_picker.value, int):
                cases = record.get("cases") or []
                if 0 <= case_picker.value < len(cases):
                    available = saved_plan_available(cases[case_picker.value])
            ventilation_evaluate.set_enabled(available)
            if not available and ventilation_result["evaluation"] is None:
                ventilation_status.set_text(
                    "No completed floor plan with generated openings is available for this selection."
                )

        def physical_config_from_controls():
            base = VentilationConfig()
            scenario = VentilationScenario(ventilation_scenario.value)
            return replace(
                base,
                scenario=scenario,
                reference_wind_speed_mps=float(ventilation_wind_speed.value),
                ceiling_height_m=float(ventilation_ceiling.value),
                standard_door_height_m=float(vent_door_height.value),
                general_window_height_m=float(vent_window_height.value),
                bathroom_window_height_m=float(vent_bath_window_height.value),
                cased_opening_height_m=float(vent_cased_height.value),
                open_garage_entrance_height_m=float(vent_open_garage_height.value),
                wind_facing_pressure_coefficient=float(vent_pressure_front.value),
                side_facing_pressure_coefficient=float(vent_pressure_side.value),
                opposite_facing_pressure_coefficient=float(vent_pressure_back.value),
                passage_resistance=replace(
                    base.passage_resistance,
                    coefficient=float(vent_passage_friction.value),
                    bend_coefficient=float(vent_passage_bends.value),
                ),
                availability=tuple(
                    (category, float(values[0].value), float(values[1].value))
                    for category, values in vent_availability_inputs.items()
                ),
                discharge_coefficients=tuple(
                    (category, float(control.value))
                    for category, control in vent_discharge_inputs.items()
                ),
                wind_direction_weights=tuple(
                    (direction, float(control.value))
                    for direction, control in vent_wind_weights.items()
                ),
                max_straight_hallway_section_length_m=(
                    None if vent_hallway_length.value is None else float(vent_hallway_length.value)
                ),
            )

        def scoring_config_from_controls():
            rules = tuple(
                VentilationRoomRule(
                    room_type,
                    bool(controls[0].value),
                    float(controls[1].value) if controls[0].value else None,
                    float(controls[2].value) if controls[0].value else None,
                )
                for room_type, controls in vent_rule_inputs.items()
            )
            return NaturalVentilationScoringConfig(
                room_rules=rules,
                reliability_threshold=float(vent_reliability.value),
                mean_directional_score_weight=float(vent_mean_weight.value),
                worst_direction_score_weight=float(vent_worst_weight.value),
                reliability_score_weight=float(vent_reliable_weight.value),
                weighted_room_mean_weight=float(vent_room_mean_weight.value),
                weakest_room_weight=float(vent_weakest_weight.value),
                insufficient_renewal_score_threshold=float(vent_insufficient_threshold.value),
                source_attribution_fraction_threshold=float(vent_source_threshold.value),
            )

        def fmt(value, digits=2):
            return "—" if value is None else f"{value:.{digits}f}"

        def render_ventilation(evaluation, plan):
            nonlocal ventilation_selected_section_id
            analysis = evaluation.analysis
            status = evaluation.status.value.title()
            completed = sum(item.status.value == "complete" for item in analysis.directions)
            scenario = analysis.scenario.value.replace("_", " ").title()
            ventilation_summary.set_text(
                f"{status} · Physical analysis {analysis.status.value} · Overall score {fmt(evaluation.overall_score, 1)} / 100\n"
                f"Importance-weighted room mean {fmt(evaluation.importance_weighted_room_mean, 1)} · "
                f"Weakest room {room_name(plan, evaluation.weakest_room_id) if evaluation.weakest_room_id else '—'} "
                f"({fmt(evaluation.weakest_room_score, 1)}) · Eligible rooms {evaluation.eligible_room_count}\n"
                f"Directions {completed}/8 · {scenario} · Wind "
                f"{analysis.ventilation_config.reference_wind_speed_mps:.1f} m/s · "
                f"Physical compute {analysis.total_duration_s:.3f} s"
            )
            rows = []
            for room in evaluation.rooms:
                physical = next((item for item in analysis.rooms if item.room_id == room.room_id), None)
                summaries = dict(physical.metric_summaries) if physical else {}
                age = summaries.get("age_based_ach")
                rows.append({
                    "id": str(room.room_id), "room": room_name(plan, room.room_id),
                    "type": room.room_type.value.replace("_", " ").title(),
                    "score": fmt(room.score, 1) if room.eligible else "N/A",
                    "ach": ("Unbounded" if age and age.weighted_mean_unbounded else fmt(age.weighted_mean if age else None)),
                    "target": fmt(room.target_age_based_ach),
                    "worst": fmt(room.worst_direction_score, 1) if room.eligible else "N/A",
                    "reliability": fmt(room.reliability_score, 1) if room.eligible else "N/A",
                    "status": "Complete" if room.complete else "Incomplete" if room.eligible else "Physical only",
                })
            ventilation_room_table.rows = rows
            ventilation_room_table.update()
            ventilation_rules.rows = [
                {
                    "type": room.room_type.value.replace("_", " ").title(),
                    "eligible": "Yes" if room.eligible else "No",
                    "target": fmt(room.target_age_based_ach),
                    "importance": fmt(room.importance_weight),
                }
                for room in evaluation.rooms
            ]
            ventilation_rules.update()
            ventilation_room_picker.options = {str(room.room_id): room_name(plan, room.room_id) for room in evaluation.rooms}
            if ventilation_room_picker.value not in ventilation_room_picker.options:
                ventilation_room_picker.value = next(iter(ventilation_room_picker.options), None)
            ventilation_room_picker.update()
            findings = [f"{finding.severity.value.upper()}: {finding.message}" for finding in evaluation.findings]
            diagnostics = [f"{item.wind_direction.value if item.wind_direction else 'Overall'}: {item.message}" for item in analysis.diagnostics]
            ventilation_findings.set_text("\n".join((findings + diagnostics)[:24]) or "No findings or diagnostics.")
            render_ventilation_room_detail()

        def render_ventilation_room_detail():
            nonlocal ventilation_selected_section_id
            evaluation = ventilation_result["evaluation"]
            plan = ventilation_result["plan"]
            if evaluation is None:
                return
            room_id = ventilation_room_picker.value
            room = next((item for item in evaluation.rooms if str(item.room_id) == str(room_id)), None)
            if room is None:
                ventilation_details.set_text("Select a room to inspect directional metrics.")
                ventilation_direction_table.rows = []
                ventilation_direction_table.update()
                ventilation_hallway_table.rows = []
                ventilation_hallway_table.update()
                ventilation_section_picker.options = {}
                ventilation_section_picker.value = None
                ventilation_section_picker.set_visibility(False)
                ventilation_section_picker.update()
                return
            sections = [item for item in evaluation.analysis.hallway_sections
                        if room.room_type is RoomType.HALLWAY and item.room_id == room.room_id]
            section_indices = {
                node.id: (node.section_index or 0) + 1
                for node in evaluation.analysis.prepared_network.nodes
                if node.kind.value == "hallway_section"
            }
            ventilation_section_picker.options = {
                item.node_id: f"Section {section_indices.get(item.node_id, 1)}"
                for item in sections
            }
            ventilation_section_picker.set_visibility(bool(sections))
            if ventilation_selected_section_id not in ventilation_section_picker.options:
                ventilation_selected_section_id = next(iter(ventilation_section_picker.options), None)
            ventilation_section_picker.value = ventilation_selected_section_id
            ventilation_section_picker.update()
            direction_value = ventilation_direction.value or "all"
            physical_room = next((item for item in evaluation.analysis.rooms if item.room_id == room.room_id), None)
            rows = []
            for item in room.directional_scores:
                metrics = item.physical_metrics
                if direction_value != "all" and item.wind_direction.value != direction_value:
                    continue
                rows.append({
                    "direction": item.wind_direction.name.replace("_", " ").title(),
                    "score": fmt(item.score, 1) if room.eligible else "N/A",
                    "age": fmt(item.age_based_ach),
                    "total": fmt(metrics.total_ach if metrics else None),
                    "outdoor": fmt(metrics.direct_outdoor_ach if metrics else None),
                    "age_s": fmt(metrics.mean_air_age_s if metrics else None),
                    "flow": (f"{fmt(metrics.incoming_airflow_m3_s)} / {fmt(metrics.outgoing_airflow_m3_s)}" if metrics else "—"),
                    "direct_in": fmt(metrics.direct_outdoor_inflow_m3_s if metrics else None),
                    "reliable": ("Yes" if item.meets_reliability_threshold is True else "No" if item.meets_reliability_threshold is False else "—"),
                    "status": item.direction_status.value.title() + " · " + item.physical_metric_status.value,
                })
            ventilation_direction_table.rows = rows
            ventilation_direction_table.update()
            hallway_rows = []
            if room.room_type is RoomType.HALLWAY:
                for section in evaluation.analysis.hallway_sections:
                    if section.room_id != room.room_id:
                        continue
                    if ventilation_selected_section_id and section.node_id != ventilation_selected_section_id:
                        continue
                    for directional in section.directional_metrics:
                        if direction_value != "all" and directional.wind_direction.value != direction_value:
                            continue
                        metrics = directional.metrics
                        hallway_rows.append({
                            "section": f"{section.node_id}",
                            "direction": directional.wind_direction.name.replace("_", " ").title(),
                            "age": fmt(metrics.age_based_ach if metrics else None),
                            "total": fmt(metrics.total_ach if metrics else None),
                            "flow": (f"{fmt(metrics.incoming_airflow_m3_s)} / {fmt(metrics.outgoing_airflow_m3_s)}" if metrics else "—"),
                            "status": metrics.metric_status.value if metrics else "Unavailable",
                        })
            ventilation_hallway_table.rows = hallway_rows
            ventilation_hallway_table.update()
            if physical_room:
                summaries = dict(physical_room.metric_summaries)
                age = summaries.get("age_based_ach")
                age_text = "unbounded" if age and age.weighted_mean_unbounded else fmt(age.weighted_mean if age else None)
                sources = ", ".join(
                    f"{item.source_type.value}: {fmt(100 * item.conditional_weighted_mean_fraction, 1)}%"
                    for item in physical_room.source_attribution
                    if item.conditional_weighted_mean_fraction is not None
                )
                total_ach = summaries.get("total_ach")
                outdoor_ach = summaries.get("direct_outdoor_ach")
                age_s = summaries.get("mean_air_age_s")
                incoming = summaries.get("incoming_airflow_m3_s")
                outgoing = summaries.get("outgoing_airflow_m3_s")
                outdoor_inflow = summaries.get("direct_outdoor_inflow_m3_s")
                ventilation_details.set_text(
                    f"{room_name(plan, room.room_id)} · {room.room_type.value.replace('_', ' ').title()}\n"
                    f"Room score {fmt(room.score, 1) if room.eligible else 'N/A'} · target {fmt(room.target_age_based_ach)} ACH · "
                    f"importance {fmt(room.importance_weight)} · mean directional {fmt(room.weighted_mean_directional_score, 1)} · "
                    f"worst {fmt(room.worst_direction_score, 1)} ({room.worst_direction.value if room.worst_direction else '—'}) · "
                    f"reliability {fmt(room.reliability_score, 1)}%\n"
                    f"Reliable directions: {', '.join(d.value for d in room.reliable_directions) or 'none'} · "
                    f"Unreliable directions: {', '.join(d.value for d in room.unreliable_directions) or 'none'}\n"
                    f"Age-based ACH mean/min/max {age_text} / {fmt(summaries.get('age_based_ach').minimum if summaries.get('age_based_ach') else None)} / "
                    f"{fmt(summaries.get('age_based_ach').maximum if summaries.get('age_based_ach') else None)} · "
                    f"Total ACH {fmt(total_ach.weighted_mean if total_ach else None)} · Direct outdoor ACH {fmt(outdoor_ach.weighted_mean if outdoor_ach else None)} · "
                    f"Mean air age {'unbounded' if age_s and age_s.weighted_mean_unbounded else fmt(age_s.weighted_mean if age_s else None)} s\n"
                    f"Incoming/outgoing {fmt(incoming.weighted_mean if incoming else None)} / {fmt(outgoing.weighted_mean if outgoing else None)} m³/s · "
                    f"Direct outdoor inflow {fmt(outdoor_inflow.weighted_mean if outdoor_inflow else None)} m³/s\n"
                    f"Stagnant: {', '.join(d.value for d in physical_room.stagnant_directions) or 'none'} · "
                    f"Unavailable: {', '.join(d.value for d in physical_room.failed_directions) or 'none'}\n"
                    f"Source attribution is airflow-path diagnostics, not pollutant concentration. {sources}"
                )

        async def refresh_ventilation_overlay(components=("volumes", "flows", "indicator")):
            nonlocal ventilation_overlay_version, ventilation_appearance_version
            evaluation = ventilation_result["evaluation"]
            plan = ventilation_result["plan"]
            if active_context_tab["value"] != "Ventilation" or evaluation is None:
                return
            ventilation_overlay_version += 1
            request_version = ventilation_overlay_version
            try:
                payload = ventilation_overlay_payload(
                    evaluation, plan,
                    metric=ventilation_metric.value or "age_based_ach",
                    direction=ventilation_direction.value or "all",
                    selected_room_id=ventilation_room_picker.value,
                    selected_section_id=ventilation_selected_section_id,
                )
                settings = {
                    "volumes": bool(ventilation_show_volumes.value),
                    "flows": bool(ventilation_show_flows.value),
                    "wind": bool(ventilation_show_wind.value),
                    "labels": bool(ventilation_show_labels.value),
                    "opacity": float(ventilation_opacity.value),
                    "height": float(ventilation_height.value),
                    "followWall": bool(ventilation_follow_wall.value),
                    "arrowScale": float(ventilation_arrow_scale.value),
                    "minFlow": float(ventilation_min_flow.value or 0),
                }
                ventilation_appearance_version += 1
                await viewer_control("setVentilationSettings", settings, ventilation_appearance_version)
                if request_version != ventilation_overlay_version:
                    return
                sent = await viewer_control(
                    "setVentilationOverlay", payload, request_version, list(components)
                )
            except (TypeError, ValueError, RuntimeError) as exc:
                ventilation_legend.set_text(f"Ventilation overlay unavailable: {exc}")
                return
            if request_version != ventilation_overlay_version:
                return
            if sent is False:
                ventilation_legend.set_text("Ventilation overlay could not be updated.")
                return
            ventilation_colorbar.style(
                "height: 8px; background: linear-gradient(90deg, "
                + ("#26b957, #8acb42, #e6cf48, #ef8b35, #d83b3b)" if not payload["higher_is_better"]
                   else "#d83b3b, #ef8b35, #e6cf48, #8acb42, #26b957)")
            )
            ventilation_legend.set_text(
                f"{payload['metric_label']} · {payload['unit']} · {payload['interpretation']} · "
                f"{payload['min']:g}–{payload['max']:g} {payload['unit']} · "
                + ("unbounded age uses worst-performance red; " if payload["metric"] == "mean_air_age_s" else "")
                + "neutral gray = unavailable or excluded · signed arrows use actual connection flow"
                + (" · select a direction for airflow arrows" if payload["direction"] == "all" else "")
            )

        async def update_ventilation_appearance(_event=None):
            nonlocal ventilation_appearance_version
            ventilation_appearance_version += 1
            request_version = ventilation_appearance_version
            settings = {
                "volumes": bool(ventilation_show_volumes.value),
                "flows": bool(ventilation_show_flows.value),
                "wind": bool(ventilation_show_wind.value),
                "labels": bool(ventilation_show_labels.value),
                "opacity": float(ventilation_opacity.value),
                "height": float(ventilation_height.value),
                    "followWall": bool(ventilation_follow_wall.value),
                "arrowScale": float(ventilation_arrow_scale.value),
                "minFlow": float(ventilation_min_flow.value or 0),
            }
            try:
                await viewer_control("setVentilationSettings", settings, request_version)
            except (TypeError, ValueError, RuntimeError) as exc:
                ventilation_legend.set_text(f"Visualization settings unavailable: {exc}")

        async def update_ventilation_selection(_event=None):
            ventilation_flow_detail.set_text("")
            render_ventilation_room_detail()
            selected_id = ventilation_room_picker.value
            ventilation_room_table.selected = [
                row for row in ventilation_room_table.rows
                if row.get("id") == selected_id
            ]
            ventilation_room_table.update()
            try:
                await viewer_control(
                    "selectVentilationRoom", ventilation_room_picker.value,
                    ventilation_selected_section_id,
                )
            except (TypeError, ValueError, RuntimeError) as exc:
                ventilation_legend.set_text(f"Room selection unavailable: {exc}")

        async def select_ventilation_table_row(event):
            if not event.selection:
                return
            ventilation_room_picker.value = str(event.selection[0].get("id"))
            await update_ventilation_selection()

        async def select_viewer_room(event):
            nonlocal ventilation_selected_section_id
            args = getattr(event, "args", None)
            detail = args.get("detail", args) if isinstance(args, dict) else None
            if not isinstance(detail, dict):
                return
            if detail.get("connectionId") is not None:
                evaluation = ventilation_result["evaluation"]
                direction = ventilation_direction.value
                directional = next((item for item in evaluation.analysis.directions
                                    if item.wind_direction.value == direction), None) if evaluation and direction != "all" else None
                airflow = next((item for item in directional.physical_metrics.airflows
                                if item.connection_id == detail["connectionId"]), None) if directional and directional.physical_metrics else None
                connection = next((item for item in evaluation.analysis.prepared_network.connections
                                   if item.id == detail["connectionId"]), None) if evaluation else None
                ventilation_flow_detail.set_text(
                    f"Connection {detail['connectionId']} · {detail['airflowM3s']:.5f} m³/s · "
                    f"{airflow.source_node_id if airflow else '—'} → {airflow.target_node_id if airflow else '—'} · "
                    f"Opening {detail.get('openingId') or 'virtual passage'} · "
                    f"{connection.category.value if connection else 'airflow'}"
                )
                return
            if detail.get("roomId") is None:
                return
            ventilation_flow_detail.set_text("")
            ventilation_room_picker.value = str(detail["roomId"])
            ventilation_selected_section_id = (
                None if detail.get("sectionId") is None else str(detail["sectionId"])
            )
            await update_ventilation_selection()

        async def clear_ventilation_overlay():
            nonlocal ventilation_overlay_version
            ventilation_overlay_version += 1
            try:
                await viewer_control("clearVentilationOverlay", ventilation_overlay_version)
            except (TypeError, ValueError, RuntimeError):
                pass

        async def evaluate_ventilation():
            nonlocal ventilation_generation
            if record is None or not isinstance(case_picker.value, int):
                ventilation_status.set_text("No completed floor plan selected; ventilation evaluation is unavailable.")
                return
            cases = record.get("cases") or []
            index = case_picker.value
            if not 0 <= index < len(cases):
                ventilation_status.set_text("The selected floor plan is unavailable.")
                return
            try:
                physical = physical_config_from_controls()
                scoring = scoring_config_from_controls()
            except (TypeError, ValueError) as exc:
                ventilation_status.set_text(f"Configuration invalid: {exc}")
                return
            ventilation_generation += 1
            generation = ventilation_generation
            key = (run_picker.value, index)
            ventilation_result.update(evaluation=None, plan=None, key=None)
            await clear_ventilation_overlay()
            ventilation_summary.set_text("Evaluation running…")
            ventilation_room_table.rows = []
            ventilation_room_table.update()
            ventilation_evaluate.set_enabled(False)
            ventilation_status.set_text("Preparing and analyzing the selected completed floor plan…")
            saved_record, saved_case = record, cases[index]
            request_cache = dict(ventilation_cache)
            try:
                evaluation = await run.io_bound(
                    evaluate_saved_plan, saved_record, saved_case, physical, scoring, request_cache
                )
            except Exception as exc:
                if generation == ventilation_generation:
                    ventilation_result.update(evaluation=None, plan=None, key=None)
                    ventilation_status.set_text(f"Ventilation evaluation failed: {exc}")
                    ventilation_summary.set_text("No current ventilation result is available.")
                    update_ventilation_availability()
                return
            if generation != ventilation_generation or key != (run_picker.value, case_picker.value):
                update_ventilation_availability()
                return
            ventilation_cache.clear()
            ventilation_cache.update(request_cache)
            ventilation_result.update(evaluation=evaluation, plan=ventilation_cache.get("plan"), key=key)
            render_ventilation(evaluation, ventilation_result["plan"])
            ventilation_status.set_text(
                "Evaluation incomplete; available directional results are retained." if evaluation.status.value == "incomplete"
                else "Evaluation completed." if evaluation.status.value == "completed"
                else "No eligible rooms; physical results are available."
            )
            try:
                if (physical_config_from_controls() != physical
                        or scoring_config_from_controls() != scoring):
                    ventilation_status.set_text(
                        "Evaluation completed with the settings captured at start. Controls changed during analysis; evaluate again to apply edits."
                    )
            except (TypeError, ValueError):
                ventilation_status.set_text(
                    "Evaluation completed with the settings captured at start. Current edited configuration is invalid."
                )
            update_ventilation_availability()
            if active_context_tab["value"] == "Ventilation":
                await refresh_ventilation_overlay()

        def reset_ventilation_physical():
            defaults = VentilationConfig()
            ventilation_scenario.value = defaults.scenario.value
            ventilation_wind_speed.value = defaults.reference_wind_speed_mps
            ventilation_ceiling.value = defaults.ceiling_height_m
            vent_door_height.value = defaults.standard_door_height_m
            vent_window_height.value = defaults.general_window_height_m
            vent_bath_window_height.value = defaults.bathroom_window_height_m
            vent_hallway_length.value = defaults.max_straight_hallway_section_length_m
            vent_cased_height.value = defaults.cased_opening_height_m
            vent_open_garage_height.value = defaults.open_garage_entrance_height_m
            vent_pressure_front.value = defaults.wind_facing_pressure_coefficient
            vent_pressure_side.value = defaults.side_facing_pressure_coefficient
            vent_pressure_back.value = defaults.opposite_facing_pressure_coefficient
            vent_passage_friction.value = defaults.passage_resistance.coefficient
            vent_passage_bends.value = defaults.passage_resistance.bend_coefficient
            for category, normal, open_house in defaults.availability:
                vent_availability_inputs[category][0].value = normal
                vent_availability_inputs[category][1].value = open_house
            for category, control in vent_discharge_inputs.items():
                control.value = defaults.discharge_coefficient(category)
            for direction, weight in defaults.wind_direction_weights:
                vent_wind_weights[direction].value = weight

        def reset_ventilation_scoring():
            defaults = NaturalVentilationScoringConfig()
            for rule in defaults.room_rules:
                controls = vent_rule_inputs[rule.room_type]
                controls[0].value = rule.eligible
                controls[1].value = rule.target_age_based_ach
                controls[2].value = rule.importance_weight
            vent_reliability.value = defaults.reliability_threshold
            vent_mean_weight.value = defaults.mean_directional_score_weight
            vent_worst_weight.value = defaults.worst_direction_score_weight
            vent_reliable_weight.value = defaults.reliability_score_weight
            vent_room_mean_weight.value = defaults.weighted_room_mean_weight
            vent_weakest_weight.value = defaults.weakest_room_weight
            vent_insufficient_threshold.value = defaults.insufficient_renewal_score_threshold
            vent_source_threshold.value = defaults.source_attribution_fraction_threshold

        async def change_ventilation_direction(_event=None):
            render_ventilation_room_detail()
            await refresh_ventilation_overlay()

        async def change_ventilation_metric(_event=None):
            render_ventilation_room_detail()
            await refresh_ventilation_overlay()

        async def change_ventilation_section(event):
            nonlocal ventilation_selected_section_id
            ventilation_selected_section_id = event.value
            await update_ventilation_selection()

        def ventilation_config_edited(_event=None):
            if ventilation_result["evaluation"] is not None:
                ventilation_status.set_text(
                    "Configuration edited. Displayed results use the previously applied settings; evaluate to apply changes."
                )

        ventilation_evaluate.on_click(evaluate_ventilation)
        vent_reset.on_click(reset_ventilation_physical)
        vent_scoring_reset.on_click(reset_ventilation_scoring)
        ventilation_direction.on_value_change(change_ventilation_direction)
        ventilation_metric.on_value_change(change_ventilation_metric)
        ventilation_room_picker.on_value_change(update_ventilation_selection)
        ventilation_section_picker.on_value_change(change_ventilation_section)
        for control in (
            ventilation_show_volumes, ventilation_show_flows, ventilation_show_wind,
            ventilation_show_labels, ventilation_opacity, ventilation_height, ventilation_follow_wall,
            ventilation_arrow_scale, ventilation_min_flow,
        ):
            control.on_value_change(update_ventilation_appearance)
        viewport.on(
            "v01a-room-selected", select_viewer_room,
            js_handler="(event) => emit(event.detail)",
        )
        ventilation_room_table.on_select(select_ventilation_table_row)
        for control in (
            ventilation_scenario, ventilation_wind_speed, ventilation_ceiling,
            vent_door_height, vent_window_height, vent_bath_window_height,
            vent_hallway_length, vent_pressure_front, vent_pressure_side,
            vent_pressure_back, vent_passage_friction, vent_passage_bends,
            vent_open_garage_height, vent_cased_height, vent_reliability,
            vent_mean_weight, vent_worst_weight, vent_reliable_weight,
            vent_room_mean_weight, vent_weakest_weight,
            vent_insufficient_threshold, vent_source_threshold,
            *vent_wind_weights.values(), *vent_discharge_inputs.values(),
            *(item for inputs in vent_availability_inputs.values() for item in inputs),
            *(item for inputs in vent_rule_inputs.values() for item in inputs),
        ):
            control.on_value_change(ventilation_config_edited)

        def area_text(value):
            return f"{value:.2f} m²"

        def length_text(value):
            return f"{value:.2f} m"

        def show_quantity(key, value):
            quantity_values[key].set_text(value)

        def clear_quantity_results(message=None):
            for value in quantity_values.values():
                value.set_text("—")
            for table in quantity_tables.values():
                table.rows = []
                table.update()
            for group in quantity_result_groups.values():
                group.set_visibility(False)
            if message is not None:
                quantity_status.set_text(message)

        def render_quantities(result, config):
            for group in quantity_result_groups.values():
                group.set_visibility(True)
            for row in quantity_rows.values():
                row.set_visibility(True)
            areas = result.measurements.floor_areas
            for key, value in (
                ("original_area", areas.original_occupied_area_m2),
                ("gross_footprint", areas.gross_building_footprint_m2),
                ("wall_footprint", areas.floor_level_wall_footprint_m2),
                ("net_area", areas.total_net_usable_area_m2),
            ):
                show_quantity(key, area_text(value))
            quantity_tables["room_areas"].rows = [
                {
                    "id": str(item.room_id),
                    "room": f"{item.room_id} ({item.room_type.value.replace('_', ' ')})",
                    "area": f"{item.net_area_m2:.2f}",
                }
                for item in areas.rooms
            ]
            quantity_tables["room_areas"].update()

            tile_groups = (
                ("general_floor", result.materials.general_floor_tiles, config.general_floor_tiles),
                ("bathroom_floor", result.materials.bathroom_floor_tiles, config.bathroom_floor_tiles),
                ("bathroom_wall", result.materials.bathroom_wall_tiles, config.bathroom_wall_tiles),
            )
            for key, tile, dimensions in tile_groups:
                show_quantity(f"{key}_net", area_text(tile.net_coverage_area_m2))
                show_quantity(f"{key}_required_area", area_text(tile.required_coverage_area_m2))
                show_quantity(
                    f"{key}_dimensions",
                    f"{dimensions.width * 100:.0f} × {dimensions.length * 100:.0f} mm",
                )
                show_quantity(f"{key}_minimum", f"{tile.minimum_tile_count:,} tiles")
                show_quantity(f"{key}_purchase", f"{tile.purchase_tile_count:,} tiles")
                show_quantity(f"{key}_wastage", f"{tile.wastage_fraction:.0%}")
            bathroom_wall = result.materials.bathroom_wall_tiles
            show_quantity("bathroom_wall_gross", area_text(bathroom_wall.gross_coverage_area_m2))
            show_quantity("bathroom_wall_deduction", area_text(bathroom_wall.opening_deduction_area_m2))
            show_quantity("bathroom_wall_height", f"{config.bathroom_tiling_height * 1000:.0f} mm")

            for key, measurement in (
                ("interior", result.measurements.interior_walls),
                ("exterior", result.measurements.exterior_walls),
            ):
                show_quantity(f"{key}_gross", area_text(measurement.gross_area_m2))
                show_quantity(f"{key}_deduction", area_text(measurement.opening_deduction_m2))
                show_quantity(f"{key}_net", area_text(measurement.net_area_m2))
            show_quantity("paintable_interior", area_text(result.measurements.paintable_walls.interior_net_area_m2))
            show_quantity("paintable_exterior", area_text(result.measurements.paintable_walls.exterior_net_area_m2))

            quantity_tables["openings"].rows = [
                {
                    "id": str(index),
                    "category": group.category.value.replace("_", " ").title(),
                    "size": f"{group.width_m:.2f} × {group.height_m:.2f}",
                    "sill": "—" if group.sill_height_m is None else f"{group.sill_height_m:.2f}",
                    "count": str(group.count),
                }
                for index, group in enumerate(result.measurements.opening_counts)
            ]
            quantity_tables["openings"].update()

            skirting = result.materials.skirting
            for key, value in (
                ("skirting_gross", length_text(skirting.gross_eligible_length_m)),
                ("skirting_deduction", length_text(skirting.opening_deduction_m)),
                ("skirting_net", length_text(skirting.net_required_length_m)),
                ("skirting_purchase", length_text(skirting.purchase_length_m)),
                ("skirting_net_ft", f"{skirting.net_required_length_ft:.2f} ft"),
                ("skirting_purchase_ft", f"{skirting.purchase_length_ft:.2f} ft"),
            ):
                show_quantity(key, value)

            hidden_rows = {
                "general_floor": ("gross", "deduction", "height"),
                "bathroom_floor": ("gross", "deduction", "height"),
                "bathroom_wall": (),
            }
            for group, fields in hidden_rows.items():
                for field in fields:
                    quantity_rows[f"{group}_{field}"].set_visibility(False)
            quantity_status.set_text("Quantities calculated from the completed opening-generation floor plan.")

        def quantity_geometry_key(run_id, case_index, config):
            dimensions = (
                config.wall_thickness,
                config.wall_height,
                config.door_height,
                config.cased_opening_height,
                config.window_height,
                config.window_sill_height,
                config.bathroom_window_height,
                config.bathroom_window_sill_height,
            )
            return run_id, case_index, dimensions

        async def set_wall_cutaway_limit(maximum):
            height_slider.props.update({"max": maximum})
            height_slider.value = min(float(height_slider.value or 0), maximum)
            height_slider.update()
            height_label.set_text(f"Wall cutaway: {height_slider.value:.1f} m")
            await viewer_control("setSetting", "wallHeightMax", maximum)
            await viewer_control("setSetting", "wallHeight", height_slider.value)

        async def synchronize_quantity_viewer(result, config, generation):
            if (
                active_context_tab["value"] != "Quantities"
                or generation != quantity_cache["generation"]
                or record is None
                or not isinstance(case_picker.value, int)
            ):
                return
            run_id = run_picker.value
            case_index = case_picker.value
            geometry_key = quantity_geometry_key(run_id, case_index, config)
            if quantity_cache["geometry_key"] == geometry_key:
                return
            cases = record.get("cases") or []
            if not 0 <= case_index < len(cases):
                return
            saved_record, saved_case = record, cases[case_index]
            try:
                payload = await run.io_bound(
                    quantity_payload, saved_record, saved_case, result
                )
            except Exception as exc:
                if generation == quantity_cache["generation"]:
                    quantity_status.set_text(f"Physical geometry unavailable: {exc}")
                    quantity_cache["geometry_key"] = None
                    await update_viewer(None, preserve_camera=True)
                return
            if (
                generation != quantity_cache["generation"]
                or active_context_tab["value"] != "Quantities"
            ):
                return
            try:
                await set_wall_cutaway_limit(config.wall_height)
                sent = await update_viewer(payload, preserve_camera=True)
            except (RuntimeError, TypeError, ValueError) as exc:
                quantity_status.set_text(f"Physical geometry could not be displayed: {exc}")
                return
            if sent and generation == quantity_cache["generation"]:
                quantity_cache["geometry_key"] = geometry_key
                quantity_cache["overlay_key"] = None
            elif not sent and generation == quantity_cache["generation"]:
                quantity_status.set_text("Physical geometry could not be displayed.")

        def update_quantity_legend(mode, show_grid):
            floor_mode = mode == "floor_tiles"
            quantity_show_grid.set_visibility(floor_mode)
            quantity_overlay_note.set_visibility(floor_mode and show_grid)
            quantity_legend.set_visibility(mode != "none")
            quantity_legend_general.set_visibility(floor_mode)
            quantity_legend_bathroom.set_visibility(floor_mode)
            quantity_legend_wall.set_visibility(mode == "bathroom_wall_tiles")
            quantity_legend_interior.set_visibility(mode == "interior_paintable")
            quantity_legend_exterior.set_visibility(mode == "exterior_paintable")
            quantity_legend_skirting.set_visibility(mode == "skirting")

        def quantity_overlay_key(run_id, case_index, config, mode, show_grid):
            return (
                run_id,
                case_index,
                mode,
                bool(show_grid and mode == "floor_tiles"),
                config.wall_thickness,
                config.wall_height,
                config.door_height,
                config.cased_opening_height,
                config.window_height,
                config.window_sill_height,
                config.bathroom_window_height,
                config.bathroom_window_sill_height,
                config.general_floor_tiles,
                config.bathroom_floor_tiles,
                config.bathroom_wall_tiles,
                config.bathroom_tiling_height,
            )

        async def refresh_quantity_overlay(result, config, generation):
            nonlocal quantity_overlay_version
            mode = quantity_visual_mode.value or "none"
            show_grid = bool(quantity_show_grid.value and mode == "floor_tiles")
            update_quantity_legend(mode, show_grid)
            if (
                active_context_tab["value"] != "Quantities"
                or generation != quantity_cache["generation"]
            ):
                return
            run_id, case_index = run_picker.value, case_picker.value
            result_key = (run_id, case_index, config)
            geometry_key = quantity_geometry_key(run_id, case_index, config)
            if (
                quantity_cache["key"] != result_key
                or quantity_cache["result"] is not result
                or quantity_cache["geometry_key"] != geometry_key
            ):
                return
            quantity_overlay_version += 1
            request_version = quantity_overlay_version
            key = quantity_overlay_key(run_id, case_index, config, mode, show_grid)
            if quantity_cache["overlay_key"] == key:
                return
            try:
                payload = await run.io_bound(
                    quantity_overlay_payload, result, config, mode, show_grid=show_grid
                )
            except Exception as exc:
                if generation == quantity_cache["generation"]:
                    quantity_status.set_text(f"Quantity overlay unavailable: {exc}")
                return
            if (
                generation != quantity_cache["generation"]
                or request_version != quantity_overlay_version
                or active_context_tab["value"] != "Quantities"
            ):
                return
            try:
                sent = await viewer_control(
                    "setQuantityOverlay", payload, request_version
                )
            except (RuntimeError, TypeError, ValueError) as exc:
                quantity_status.set_text(f"Quantity overlay could not be displayed: {exc}")
                return
            if (
                sent is not False
                and generation == quantity_cache["generation"]
                and request_version == quantity_overlay_version
            ):
                quantity_cache["overlay_key"] = key

        async def refresh_quantities():
            if record is None or not isinstance(case_picker.value, int):
                clear_quantity_results("Select a completed saved case with generated openings.")
                quantity_cache["geometry_key"] = None
                if active_context_tab["value"] == "Quantities":
                    await update_viewer(None, preserve_camera=True)
                return
            cases = record.get("cases") or []
            index = case_picker.value
            if not 0 <= index < len(cases):
                clear_quantity_results("The selected case is unavailable.")
                quantity_cache["geometry_key"] = None
                await update_viewer(None, preserve_camera=True)
                return
            config = quantity_config["value"]
            key = (run_picker.value, index, config)
            if quantity_cache["key"] == key and quantity_cache["result"] is not None:
                render_quantities(quantity_cache["result"], config)
                await synchronize_quantity_viewer(
                    quantity_cache["result"], config, quantity_cache["generation"]
                )
                await refresh_quantity_overlay(
                    quantity_cache["result"], config, quantity_cache["generation"]
                )
                return
            if quantity_cache["pending_key"] == key:
                return
            quantity_cache["generation"] += 1
            generation = quantity_cache["generation"]
            quantity_cache["pending_key"] = key
            clear_quantity_results("Calculating quantities…")
            quantity_cache["overlay_key"] = None
            await invalidate_quantity_overlay(clear=True)
            if quantity_cache["geometry_key"] != quantity_geometry_key(
                run_picker.value, index, config
            ):
                quantity_cache["geometry_key"] = None
                await update_viewer(None, preserve_camera=True)
            try:
                result = await run.io_bound(
                    calculate_case_quantities, record, cases[index], config
                )
            except Exception as exc:
                if generation == quantity_cache["generation"]:
                    quantity_cache["pending_key"] = None
                    quantity_cache["key"] = None
                    quantity_cache["result"] = None
                    quantity_cache["geometry_key"] = None
                    clear_quantity_results(f"Quantities unavailable: {exc}")
                    if active_context_tab["value"] == "Quantities":
                        await update_viewer(None, preserve_camera=True)
                return
            if generation != quantity_cache["generation"]:
                return
            quantity_cache["pending_key"] = None
            quantity_cache["key"] = key
            quantity_cache["result"] = result
            render_quantities(result, config)
            await synchronize_quantity_viewer(result, config, generation)
            await refresh_quantity_overlay(result, config, generation)

        def update_replay_controls():
            count = len(replay_frames)
            replay_timeline.props.update({"min": 0, "max": max(0, count - 1), "step": 1})
            replay_timeline.value = min(replay_index, max(0, count - 1))
            replay_timeline.set_enabled(count > 1)
            if count:
                replay_stage_name.set_text(replay_frames[replay_index]["name"])
                replay_stage_position.set_text(f"Stage {replay_index + 1} of {count}")
            else:
                replay_stage_name.set_text("No successful stages with usable floor plans.")
                replay_stage_position.set_text("No usable stages")
            playing = bool(replay_timer and replay_timer.active)
            replay_first.set_enabled(count > 1 and replay_index > 0)
            replay_previous.set_enabled(count > 1 and replay_index > 0)
            replay_next.set_enabled(count > 1 and replay_index < count - 1)
            replay_last.set_enabled(count > 1 and replay_index < count - 1)
            replay_play.set_enabled(count > 1 and not playing)
            replay_pause.set_enabled(playing)
            replay_interval.set_enabled(count > 1)
            animate_replay.set_enabled(count > 1)
            replay_timeline.update()
            replay_stage_name.update()
            replay_stage_position.update()

        async def pause_replay():
            if replay_timer:
                replay_timer.active = False
            update_replay_controls()

        def update_traffic_availability():
            available = current_traffic.get("available", False)
            enabled = (
                available
                and replay_traffic_allowed
                and active_context_tab["value"] != "Quantities"
            )
            if not available:
                traffic_message.set_text(current_traffic.get("message", ""))
            elif not replay_traffic_allowed:
                traffic_message.set_text("Traffic overlays apply only to the evaluated floor-plan stage.")
            traffic_message.set_visibility(not available or not replay_traffic_allowed)
            show_paths.set_enabled(enabled)
            show_heatmap.set_enabled(enabled)
            heatmap_controls.set_visibility(enabled and show_heatmap.value)
            heatmap_opacity.set_enabled(enabled and show_heatmap.value)
            heatmap_spread.set_enabled(enabled and show_heatmap.value)
            route_picker.set_enabled(enabled)
            color_picker.set_enabled(enabled)
            mute_rooms.set_enabled(enabled and (show_paths.value or show_heatmap.value))
            highlight_route.set_enabled(
                enabled and show_paths.value and route_picker.value != "all"
            )
            score_legend.set_visibility(enabled and color_picker.value == "score")

        async def select_replay_frame(index):
            nonlocal replay_index, replay_traffic_allowed, replay_selection_generation
            nonlocal replay_transition_pending
            if not replay_frames:
                return
            next_index = max(0, min(int(index), len(replay_frames) - 1))
            animated = animate_replay.value and next_index != replay_index
            replay_index = next_index
            replay_selection_generation += 1
            selection = replay_selection_generation
            frame = replay_frames[replay_index]
            traffic_allowed = frame["traffic_eligible"]
            replay_traffic_allowed = False if animated else traffic_allowed
            replay_transition_pending = animated
            update_replay_controls()
            update_traffic_availability()
            sent = False
            if animated:
                try:
                    result = await ui.run_javascript(
                        f"import({json.dumps(viewer_url)}).then(module => "
                        f"module.transitionTo(getHtmlElement({viewport.id}),"
                        f"{json.dumps(frame['payload'], allow_nan=False)},500))",
                        timeout=5.0,
                    )
                    if selection != replay_selection_generation:
                        return
                    sent = result is not False
                    if not sent:
                        sent = await update_viewer(frame["payload"], preserve_camera=True)
                    elif isinstance(result, dict):
                        payload_status.set_text(
                            f"Payload received | {result.get('rooms', 0)} rooms | "
                            f"{result.get('walls', 0)} walls | {result.get('openings', 0)} openings"
                        )
                except (TypeError, ValueError, RuntimeError, TimeoutError) as exc:
                    if selection != replay_selection_generation:
                        return
                    result_status.set_text(f"Could not animate replay frame: {exc}")
                    sent = await update_viewer(frame["payload"], preserve_camera=True)
            else:
                sent = await update_viewer(frame["payload"], preserve_camera=True)
            if selection != replay_selection_generation:
                return
            replay_transition_pending = False
            if sent:
                replay_traffic_allowed = traffic_allowed
                update_traffic_availability()
                await change_traffic()

        async def advance_replay():
            if replay_transition_pending:
                return
            if replay_index >= len(replay_frames) - 1:
                await pause_replay()
                return
            await select_replay_frame(replay_index + 1)
            if replay_index >= len(replay_frames) - 1:
                await pause_replay()

        async def play_replay():
            if len(replay_frames) < 2 or replay_timer is None:
                return
            if replay_index >= len(replay_frames) - 1:
                await select_replay_frame(0)
            replay_timer.interval = replay_interval.value
            replay_timer.active = True
            update_replay_controls()

        def change_replay_interval(event):
            replay_interval_label.set_text(f"Playback interval: {event.value:.1f} s")
            if replay_timer:
                replay_timer.interval = event.value

        def clear_replay():
            nonlocal replay_frames, replay_index, replay_traffic_allowed, replay_selection_generation
            nonlocal replay_transition_pending
            replay_selection_generation += 1
            replay_frames = []
            replay_index = 0
            replay_traffic_allowed = False
            replay_transition_pending = False
            update_replay_controls()
            update_traffic_availability()

        replay_timer = ui.timer(1.5, advance_replay, active=False)

        def update_traffic_controls(data):
            nonlocal current_traffic
            current_traffic = data
            available = data.get("available", False)
            if not available:
                show_paths.value = False
                show_heatmap.value = False
            options = {"all": "All routes"}
            options.update({str(i): route["name"] for i, route in enumerate(data.get("routes", []))})
            route_picker.options = options
            route_picker.value = "all"
            route_picker.update()
            route_detail.set_text("")
            score_legend.set_visibility(available and color_picker.value == "score")
            update_traffic_availability()

        def update_route_detail():
            selected = route_picker.value
            routes = current_traffic.get("routes", [])
            route = (routes[int(selected)] if selected is not None and str(selected).isdigit()
                     and int(selected) < len(routes) else None)
            active = (current_traffic.get("available", False) and replay_traffic_allowed
                      and active_context_tab["value"] != "Quantities"
                      and (show_paths.value or show_heatmap.value))
            update_traffic_availability()
            heatmap_controls.set_visibility(active and show_heatmap.value)
            heatmap_opacity.set_enabled(active and show_heatmap.value)
            heatmap_spread.set_enabled(active and show_heatmap.value)
            highlight_route.set_enabled(active and show_paths.value and route is not None)
            if not route or not replay_traffic_allowed:
                route_detail.set_text("")
            else:
                distance = route.get("distance")
                score = route.get("score")
                detail = []
                if isinstance(distance, (int, float)):
                    detail.append(
                        f"Walking distance: {distance / current_traffic.get('units', 10):.2f} m"
                    )
                if isinstance(score, (int, float)):
                    detail.append(f"Evaluation score: {score:.1f} / 100")
                route_detail.set_text(" · ".join(detail) or "No distance or score was saved.")
            score_legend.set_visibility(
                replay_traffic_allowed and color_picker.value == "score"
                and current_traffic.get("available", False)
                and active_context_tab["value"] != "Quantities"
            )

        async def change_traffic(_event=None):
            update_route_detail()
            traffic_visible = (
                replay_traffic_allowed and active_context_tab["value"] != "Quantities"
            )
            await viewer_control("setTraffic", {
                "visible": traffic_visible and show_paths.value,
                "heatmap": traffic_visible and show_heatmap.value,
                "opacity": heatmap_opacity.value / 100,
                "spread": heatmap_spread.value,
                "route": route_picker.value,
                "colorBy": color_picker.value,
                "muteRooms": mute_rooms.value,
                "highlight": traffic_visible and highlight_route.value,
            })

        async def update_viewer(payload, *, preserve_camera=False):
            nonlocal viewer_payload_version
            viewer_payload_version += 1
            try:
                options = json.dumps({
                    "preserveCamera": preserve_camera,
                    "payloadVersion": viewer_payload_version,
                })
                result = await ui.run_javascript(
                    f"import({json.dumps(viewer_url)}).then(module => "
                    f"module.update(getHtmlElement({viewport.id}),"
                    f"{json.dumps(payload, allow_nan=False)},{options}))",
                    timeout=30.0,
                )
            except (TypeError, ValueError, RuntimeError, TimeoutError) as exc:
                result_status.set_text(f"Could not send the floor-plan payload: {exc}")
                return False
            if result is False:
                return False
            if isinstance(result, dict):
                payload_status.set_text(
                    f"Payload received · {result.get('rooms', 0)} rooms · "
                    f"{result.get('walls', 0)} walls · {result.get('openings', 0)} openings"
                )
            return True

        async def render_case():
            nonlocal replay_frames, replay_index, replay_traffic_allowed, replay_selection_generation
            nonlocal replay_transition_pending
            quantity_cache["generation"] += 1
            quantity_cache["pending_key"] = None
            clear_quantity_results("Loading quantities for the selected case…")
            await invalidate_quantity_overlay(clear=True)
            if active_context_tab["value"] == "Quantities":
                quantity_cache["geometry_key"] = None
                quantity_status.set_text("Loading physical geometry for the selected case…")
                await update_viewer(None, preserve_camera=True)
            replay_selection_generation += 1
            replay_transition_pending = False
            if record is None or case_picker.value is None:
                result_status.set_text("Select a saved run and case.")
                clear_replay()
                update_traffic_controls({"available": False, "message": "Select a saved case.", "routes": []})
                await update_viewer(
                    None, preserve_camera=active_context_tab["value"] == "Quantities"
                )
                if active_context_tab["value"] == "Quantities":
                    await refresh_quantities()
                return

            cases = record.get("cases") or []
            index = case_picker.value
            if not isinstance(index, int) or not 0 <= index < len(cases):
                result_status.set_text("The selected case is unavailable.")
                clear_replay()
                update_traffic_controls({"available": False, "message": "Selected case is unavailable.", "routes": []})
                await update_viewer(
                    None, preserve_camera=active_context_tab["value"] == "Quantities"
                )
                if active_context_tab["value"] == "Quantities":
                    await refresh_quantities()
                return
            case = cases[index]
            name = str(case.get("name") or f"Case {index + 1}")
            try:
                frames = _replay_frames(record, case)
                if not frames:
                    result_status.set_text(
                        f"{name} has no successful stage with a usable floor plan."
                    )
                    clear_replay()
                    update_traffic_controls({"available": False,
                                              "message": "No usable stage floor plans are available.",
                                              "routes": []})
                    await update_viewer(
                        None, preserve_camera=active_context_tab["value"] == "Quantities"
                    )
                    if active_context_tab["value"] == "Quantities":
                        await refresh_quantities()
                    return
                replay_frames = frames
                replay_index = len(frames) - 1
                evaluated_stage = (OPENING_STAGE if case.get("scoring_basis") == "openings"
                                   else "Post-process")
                payload = frames[-1]["payload"]
                traffic = traffic_payload(case, payload.get("rooms", []), payload)
                traffic["units"] = payload.get("units", 10)
                for frame in frames:
                    frame["traffic_eligible"] = (
                        frame.get("stage_name", frame["name"]) == evaluated_stage
                        and traffic.get("available", False)
                    )
                    frame["payload"]["traffic"] = (
                        traffic if frame["traffic_eligible"] else {
                            "available": False,
                            "message": "Traffic overlays apply only to the evaluated floor-plan stage.",
                            "routes": [], "units": traffic["units"],
                        }
                    )
                replay_traffic_allowed = frames[-1]["traffic_eligible"]
                update_replay_controls()
                update_traffic_controls(traffic)
                sent = (
                    True
                    if active_context_tab["value"] == "Quantities"
                    else await update_viewer(payload)
                )
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                result_status.set_text(f"Saved floor-plan data is invalid: {exc}")
                clear_replay()
                update_traffic_controls({"available": False,
                                         "message": "Saved case data is invalid.", "routes": []})
                await update_viewer(
                    None, preserve_camera=active_context_tab["value"] == "Quantities"
                )
                if active_context_tab["value"] == "Quantities":
                    await refresh_quantities()
                return
            if not sent:
                return
            await change_traffic()
            result_status.set_text(
                f"Run #{run_picker.value} · {name} · {case.get('status', 'unknown')}"
            )
            if active_context_tab["value"] == "Quantities":
                await refresh_quantities()

        async def change_context_tab(event):
            nonlocal replay_traffic_allowed, ventilation_overlay_version, ventilation_appearance_version, replay_index
            selected = str(event.value)
            was_quantities = active_context_tab["value"] == "Quantities"
            was_ventilation = active_context_tab["value"] == "Ventilation"
            active_context_tab["value"] = selected
            if was_ventilation and selected != "Ventilation":
                ventilation_overlay_version += 1
                ventilation_appearance_version += 1
                await viewer_control("setVentilationSettings", {
                    "volumes": False, "flows": False, "wind": False, "labels": False,
                    "opacity": float(ventilation_opacity.value),
                    "height": float(ventilation_height.value),
                    "followWall": bool(ventilation_follow_wall.value),
                    "arrowScale": float(ventilation_arrow_scale.value),
                    "minFlow": float(ventilation_min_flow.value or 0),
                }, ventilation_appearance_version)
            if was_quantities and selected != "Quantities":
                await invalidate_quantity_overlay(clear=True)
            if selected == "Quantities":
                await pause_replay()
                await set_wall_cutaway_limit(quantity_config["value"].wall_height)
                replay_traffic_allowed = False
                update_traffic_availability()
                await change_traffic()
                await refresh_quantities()
            elif was_quantities:
                quantity_cache["generation"] += 1
                quantity_cache["pending_key"] = None
                quantity_cache["geometry_key"] = None
                await set_wall_cutaway_limit(2.8)
                normal_payload = (
                    replay_frames[replay_index]["payload"] if replay_frames else None
                )
                await update_viewer(normal_payload, preserve_camera=True)
                replay_traffic_allowed = bool(
                    replay_frames and replay_frames[replay_index]["traffic_eligible"]
                )
                update_traffic_availability()
                await change_traffic()
            if selected == "Ventilation":
                if replay_frames and replay_index != len(replay_frames) - 1:
                    replay_index = len(replay_frames) - 1
                    update_replay_controls()
                    await update_viewer(replay_frames[replay_index]["payload"], preserve_camera=True)
                    replay_traffic_allowed = replay_frames[replay_index]["traffic_eligible"]
                    update_traffic_availability()
                await refresh_ventilation_overlay()

        async def load_run(run_id):
            nonlocal record, load_generation
            ventilation_evaluate.set_enabled(False)
            await pause_replay()
            clear_replay()
            load_generation += 1
            quantity_cache["generation"] += 1
            quantity_cache["pending_key"] = None
            quantity_cache["geometry_key"] = None
            invalidate_ventilation_result("Select a completed saved case, then evaluate ventilation.")
            await clear_ventilation_overlay()
            clear_quantity_results("Loading the selected saved run…")
            await invalidate_quantity_overlay(clear=True)
            generation = load_generation
            if active_context_tab["value"] == "Quantities":
                quantity_status.set_text("Loading the selected saved run…")
                await update_viewer(None, preserve_camera=True)
            if run_id is None:
                record = None
                case_picker.options = {}
                case_picker.value = None
                case_picker.update()
                result_status.set_text("Select a saved run and case.")
                update_traffic_controls({
                    "available": False, "message": "Select a saved case.", "routes": [],
                })
                quantity_status.set_text("Select a completed saved case with generated openings.")
                await update_viewer(
                    None, preserve_camera=active_context_tab["value"] == "Quantities"
                )
                return
            try:
                loaded = await run.io_bound(store.read_run, int(run_id))
            except (OSError, RuntimeError, ValueError, TypeError) as exc:
                if generation == load_generation:
                    record = None
                    case_picker.options = {}
                    case_picker.value = None
                    case_picker.update()
                    result_status.set_text(f"Could not load run #{run_id}: {exc}")
                    quantity_status.set_text("Quantities unavailable: the saved run could not be loaded.")
                    update_traffic_controls({"available": False, "message": "Run could not be loaded.", "routes": []})
                    await update_viewer(
                        None, preserve_camera=active_context_tab["value"] == "Quantities"
                    )
                return
            if generation != load_generation:
                return
            cases = (loaded.get("cases") or []) if isinstance(loaded, dict) else None
            if not isinstance(loaded, dict) or not isinstance(cases, list) or any(
                not isinstance(case, dict) for case in cases
            ):
                record = None
                case_picker.options = {}
                case_picker.value = None
                case_picker.update()
                result_status.set_text(f"Run #{run_id} contains invalid saved case data.")
                quantity_status.set_text("Quantities unavailable: saved case data is invalid.")
                update_traffic_controls({"available": False, "message": "Saved case data is invalid.", "routes": []})
                await update_viewer(
                    None, preserve_camera=active_context_tab["value"] == "Quantities"
                )
                return
            loaded["cases"] = cases
            record = loaded
            case_picker.options = {
                index: f"{case.get('name') or f'Case {index + 1}'} · "
                f"{case.get('status', 'unknown')}"
                for index, case in enumerate(cases)
            }
            case_picker.value = next(iter(case_picker.options), None)
            case_picker.update()
            if not cases:
                result_status.set_text("This run has no saved cases.")
                quantity_status.set_text("This run has no saved cases.")
                update_traffic_controls({"available": False, "message": "This run has no saved cases.", "routes": []})
                await update_viewer(
                    None, preserve_camera=active_context_tab["value"] == "Quantities"
                )
            else:
                update_ventilation_availability()
                await render_case()

        async def change_run(event):
            await load_run(event.value)

        async def change_case(_event):
            invalidate_ventilation_result("Floor plan changed. Evaluate ventilation for this selected case.")
            await clear_ventilation_overlay()
            update_ventilation_availability()
            await pause_replay()
            await render_case()

        async def select_replay_timeline(event):
            await select_replay_frame(event.value)

        async def replay_first_stage():
            await select_replay_frame(0)

        async def replay_previous_stage():
            await select_replay_frame(replay_index - 1)

        async def replay_next_stage():
            await select_replay_frame(replay_index + 1)

        async def replay_last_stage():
            await select_replay_frame(len(replay_frames) - 1)

        async def change_camera(event):
            try:
                await ui.run_javascript(
                    f"import({json.dumps(viewer_url)}).then(module => "
                    f"module.setProjection(getHtmlElement({viewport.id}),"
                    f"{json.dumps(event.value)}))"
                )
            except (RuntimeError, ValueError) as exc:
                result_status.set_text(f"Could not change camera: {exc}")

        async def reset_camera():
            try:
                await ui.run_javascript(
                    f"import({json.dumps(viewer_url)}).then(module => "
                    f"module.reset(getHtmlElement({viewport.id})))"
                )
            except (RuntimeError, ValueError) as exc:
                result_status.set_text(f"Could not reset camera: {exc}")

        async def viewer_control(method, *args):
            arguments = ",".join(json.dumps(arg) for arg in args)
            return await ui.run_javascript(
                f"import({json.dumps(viewer_url)}).then(module => "
                f"module.{method}(getHtmlElement({viewport.id}),{arguments}))"
            )

        async def invalidate_quantity_overlay(*, clear=False):
            nonlocal quantity_overlay_version
            quantity_overlay_version += 1
            quantity_cache["overlay_key"] = None
            if clear:
                await viewer_control(
                    "setQuantityOverlay", {"mode": "none"}, quantity_overlay_version
                )

        async def refresh_selected_quantity_overlay():
            mode = quantity_visual_mode.value or "none"
            show_grid = bool(quantity_show_grid.value and mode == "floor_tiles")
            update_quantity_legend(mode, show_grid)
            config = quantity_config["value"]
            current_key = (run_picker.value, case_picker.value, config)
            geometry_key = quantity_geometry_key(run_picker.value, case_picker.value, config)
            valid_result = (
                quantity_cache["key"] == current_key
                and quantity_cache["result"] is not None
                and quantity_cache["geometry_key"] == geometry_key
            )
            if mode == "none" or not valid_result:
                await invalidate_quantity_overlay(clear=True)
                await viewer_control("setSetting", "quantityGrid", False)
                return
            if (
                active_context_tab["value"] == "Quantities"
                and valid_result
            ):
                await refresh_quantity_overlay(
                    quantity_cache["result"], config,
                    quantity_cache["generation"],
                )
            else:
                await invalidate_quantity_overlay(clear=True)
            await viewer_control("setSetting", "quantityGrid", show_grid)

        async def change_quantity_visual(_event):
            await refresh_selected_quantity_overlay()

        async def change_quantity_grid(_event):
            await refresh_selected_quantity_overlay()

        async def change_height(event):
            height_label.set_text(f"Wall cutaway: {event.value:.1f} m")
            await viewer_control("setSetting", "wallHeight", event.value)

        async def change_view(event):
            await viewer_control("setView", event.value)

        def bind_toggle(key, control):
            async def change(event):
                await viewer_control("setSetting", key, event.value)
            control.on_value_change(change)

        height_slider.on_value_change(change_height)
        view_picker.on_value_change(change_view)
        for key, control in toggles.items():
            bind_toggle(key, control)

        show_paths.on_value_change(change_traffic)
        show_heatmap.on_value_change(change_traffic)
        heatmap_opacity.on_value_change(change_traffic)
        heatmap_spread.on_value_change(change_traffic)
        route_picker.on_value_change(change_traffic)
        color_picker.on_value_change(change_traffic)
        mute_rooms.on_value_change(change_traffic)
        highlight_route.on_value_change(change_traffic)

        replay_timeline.on_value_change(select_replay_timeline)
        replay_first.on_click(replay_first_stage)
        replay_previous.on_click(replay_previous_stage)
        replay_play.on_click(play_replay)
        replay_pause.on_click(pause_replay)
        replay_next.on_click(replay_next_stage)
        replay_last.on_click(replay_last_stage)
        replay_interval.on_value_change(change_replay_interval)

        run_picker.on_value_change(change_run)
        case_picker.on_value_change(change_case)
        tabs.on_value_change(change_context_tab)
        quantity_visual_mode.on_value_change(change_quantity_visual)
        quantity_show_grid.on_value_change(change_quantity_grid)
        camera_picker.on_value_change(change_camera)
        reset_button.on_click(reset_camera)

        # Bind all UI events before mounting: NiceGUI can replace the viewport
        # DOM element when event listeners are registered after connection.
        client = ui.context.client
        await client.connected()
        try:
            await ui.run_javascript(
                f"import({json.dumps(viewer_url)}).then(module => "
                f"module.mount(getHtmlElement({viewport.id}),"
                f"{json.dumps(controls_url)},'orthographic'))",
                timeout=15.0,
            )
        except Exception as exc:
            result_status.set_text(f"3D viewer failed to initialize: {exc}")
            payload_status.set_text("Viewer unavailable")
            return

        try:
            history = await run.io_bound(store.history, 50)
        except (OSError, RuntimeError, ValueError) as exc:
            result_status.set_text(f"Could not list saved runs: {exc}")
            payload_status.set_text("No payload loaded")
            return
        run_picker.options = {
            run_id: f"Run #{run_id} · {status}" for run_id, status in history
        }
        run_picker.value = next(iter(run_picker.options), None)
        run_picker.update()
        if run_picker.value is None:
            result_status.set_text("No saved P-03-A runs are available.")
            payload_status.set_text("No payload loaded")
        else:
            await load_run(run_picker.value)
