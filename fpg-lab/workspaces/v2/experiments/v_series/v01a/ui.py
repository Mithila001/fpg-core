"""Saved-result selection and browser viewer integration for V-01-A."""

import json
from dataclasses import replace
from pathlib import Path

from infrastructure.visualization.floor_plan import floor_plan_payload
from nicegui import run, ui

from experiments.p_series.p03a.export import export_stage
from experiments.p_series.p03a.openings import OPENING_STAGE
from experiments.p_series.p03a.storage import Store
from fpg_core.floor_plan_quantities import DEFAULT_QUANTITIES_CONFIG
from fpg_lab.ui.components import action_button
from fpg_lab.ui.result_layout import ResultWorkspace


from .walls import wall_payload
from .labels import label_regions
from .traffic import traffic_payload
from .quantities import calculate_case_quantities
from .quantity_payload import quantity_overlay_payload, quantity_payload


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

        with workspace.context("3D View").classes("v01a-visualization-context"):
            with ui.tabs().props("dense align=left no-caps").classes("w-full") as tabs:
                evaluation_tab = ui.tab("Evaluation")
                traffic_tab = ui.tab("Traffic")
                replay_tab = ui.tab("Replay")
                quantities_tab = ui.tab("Quantities")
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
                    f"{json.dumps(payload, allow_nan=False)},{options}))"
                )
            except (TypeError, ValueError, RuntimeError) as exc:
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
            nonlocal replay_traffic_allowed
            selected = str(event.value)
            was_quantities = active_context_tab["value"] == "Quantities"
            active_context_tab["value"] = selected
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

        async def load_run(run_id):
            nonlocal record, load_generation
            await pause_replay()
            clear_replay()
            load_generation += 1
            quantity_cache["generation"] += 1
            quantity_cache["pending_key"] = None
            quantity_cache["geometry_key"] = None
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
                await render_case()

        async def change_run(event):
            await load_run(event.value)

        async def change_case(_event):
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
