"""Three-page T03-A workspace."""

from fpg_lab.foundation.activity import activity
from copy import deepcopy
from time import perf_counter
import plotly.graph_objects as go
from typing import Any

from nicegui import app, run, ui

from fpg_lab.foundation.serialization import to_jsonable
from fpg_lab.ui.components import action_button, shell
from fpg_lab.ui.result_layout import ResultWorkspace
from infrastructure.visualization.floor_plan import FloorPlanCanvas, floor_plan_payload, install as install_floor_plan

from .comparison import JOBS, MODES, aggregate, execute_experiment, prepare_experiment
from .settings import system_settings

from .canvas import Canvas, install
from .evaluation import evaluate
from .geometry import eligible_hallway_lengths, footprints, initial_candidate, random_candidate
from .preparation import prepare, specification_identity, templates
from .result_visuals import evaluation_figure
from .saved_setups import delete_setup, list_setups, save_setup
from .settings import read_settings
from .storage import ROOT, latest_comparison, load_evaluation, read_case, save_evaluation
from fpg_lab.foundation.run_storage import list_runs


async def start_page():
    ui.dark_mode().enable()
    shell("T-03-A · Hint map evaluation", back_link="/")
    ui.label("Evaluate a candidate arrangement using approximate room footprints.")
    action_button("Start", role="main", on_click=lambda: ui.navigate.to("/experiments/t03a/configure"))
    recent = [row for _, row in await run.io_bound(list_runs, ROOT) if row.get("kind") == "evaluation"]
    for row in recent[:10]:
        identifier = row["run_id"]
        ui.link(row["created_at"], f"/experiments/t03a/results/{identifier}")


async def configure_page():
    install()
    ui.dark_mode().enable()
    await ui.context.client.connected()
    shell("T-03-A · Configuration", back_link="/experiments/t03a")
    ui.add_head_html('''<style>
      .t03a-workspace { height: calc(100vh - 150px); min-height: 360px; flex-wrap: nowrap; align-items: stretch; }
      .t03a-main { flex: 1 1 0; min-width: 0; min-height: 0; height: 100%; overflow: hidden; flex-wrap: nowrap; }
      .t03a-canvas { display: block; width: 100%; flex: 1 1 0; min-height: 0; }
      .t03a-sidebar { width: 340px; max-width: 40%; height: 100%; overflow-y: auto; flex-wrap: nowrap; padding: 0 8px 24px; }
    </style>''')
    saved = app.storage.tab.get("t03a_draft")
    saved_setups = list_setups()
    selected_setup = app.storage.tab.get("t03a_selected_setup")
    if selected_setup not in saved_setups:
        selected_setup = None
        app.storage.tab.pop("t03a_selected_setup", None)
    choices = templates()
    state = {"request": deepcopy(saved["request"] if saved else choices["Average"]),
             "template": saved["template"] if saved else "Average",
             "hallways": saved["hallways"] if saved else 2,
             "candidate": deepcopy(saved["candidate"]) if saved else None,
             "spec": None, "running": False, "stale": False, "revision": 0,
             "configuration_revision": 0, "room_revision": 0, "loading_room": False}
    try:
        settings = read_settings()
    except (ValueError, KeyError, TypeError) as exc:
        ui.label(f"Configuration error: {exc}").classes("text-negative")
        return

    def save():
        app.storage.tab["t03a_draft"] = {key: deepcopy(state[key])
                                         for key in ("request", "template", "hallways", "candidate")}
        app.storage.tab["t03a_draft"]["specification_id"] = state["spec"].identity

    room_pick: Any
    with ui.row().classes("w-full t03a-workspace"):
        with ui.column().classes("t03a-main"):
            canvas = Canvas(lambda event: move(event), lambda event: room_pick.set_value(event["room_id"]))
            status = ui.label()
        with ui.column().classes("t03a-sidebar"):
            setups = ui.select(list(saved_setups), value=selected_setup, label="Saved setup").classes("w-full")
            setup_name = ui.input("Setup name", value=selected_setup or "").classes("w-full")
            with ui.row():
                action_button("Edit", role="general", on_click=lambda: load_setup())
                action_button("Save", role="general", on_click=lambda: persist_setup())
                action_button("Delete", role="danger", on_click=lambda: remove_setup())
            preset = ui.select(list(choices), value=state["template"], label="Template").classes("w-full")
            size = ui.select(["small", "medium", "large"], value=state["request"]["size"], label="House size").classes("w-full")
            aspect = ui.select(["1:1", "4:3", "3:2", "16:9", "3:4", "2:3", "9:16"],
                               value=str(state["request"]["aspect_ratio"]), label="Aspect ratio",
                               with_input=True, new_value_mode="add-unique").classes("w-full")
            width = ui.number("Maximum floor width", value=state["request"]["floor_limits"]["max_width"], min=1).classes("w-full")
            length = ui.number("Maximum floor length", value=state["request"]["floor_limits"]["max_length"], min=1).classes("w-full")
            halls = ui.number("Hallways", value=state["hallways"], min=settings["hallway_count"]["min"],
                              max=settings["hallway_count"]["max"], step=1).classes("w-full")
            counts = {}
            labels = ("bedroom", "bathroom", "attached_bathroom", "living_room", "kitchen",
                      "dining_room", "veranda", "garage")
            with ui.expansion("Room inventory").classes("w-full"):
                for kind in labels:
                    count = sum(r["room_type"] == kind for r in state["request"]["rooms"])
                    counts[kind] = ui.number(kind.replace("_", " ").title(), value=count, min=0, step=1).classes("w-full")
            action_button("Prepare", role="general", on_click=lambda: prepare_form())
            with ui.expansion("Placement tools").classes("w-full"):
                action_button("Random placement", role="general", on_click=lambda: randomize())
            room_pick = ui.select({}, label="Room").classes("w-full")
            xpos = ui.number("X", value=0).classes("w-full")
            ypos = ui.number("Y", value=0).classes("w-full")
            orientation = ui.select(["horizontal", "vertical"], label="Orientation").classes("w-full")
            hall_length = ui.select([20, 30, 40, 50], label="Hallway length").classes("w-full")
            evaluate_button = action_button("Evaluate", role="main", on_click=lambda: execute())

    def load_setup():
        try:
            draft = list_setups()[setups.value]
            app.storage.tab["t03a_selected_setup"] = setups.value
            app.storage.tab["t03a_draft"] = deepcopy(draft)
            ui.navigate.to("/experiments/t03a/configure")
        except (KeyError, TypeError, OSError, ValueError) as exc:
            ui.notify(f"Cannot load setup: {exc}", type="negative")

    def setup_selected(event):
        if event.value:
            setup_name.set_value(event.value)
            load_setup()
        else:
            app.storage.tab.pop("t03a_selected_setup", None)
            setup_name.set_value("")

    setups.on_value_change(setup_selected)

    def persist_setup():
        if state["stale"] or state["running"] or not state["spec"]:
            ui.notify("Prepare the arrangement before saving.", type="warning")
            return
        try:
            save()
            save_setup(setup_name.value or setups.value or "", deepcopy(app.storage.tab["t03a_draft"]))
            setups.options = list(list_setups())
            setups.update()
            selected = (setup_name.value or setups.value).strip()
            app.storage.tab["t03a_selected_setup"] = selected
            if setups.value != selected:
                setups.set_value(selected)
            ui.notify("Setup saved")
        except (ValueError, OSError, TypeError) as exc:
            ui.notify(f"Cannot save setup: {exc}", type="negative")

    def remove_setup():
        try:
            delete_setup(setups.value)
            app.storage.tab.pop("t03a_selected_setup", None)
            setups.options = list(list_setups())
            setups.set_value(None)
            setups.update()
            ui.notify("Setup deleted")
        except (ValueError, OSError, TypeError) as exc:
            ui.notify(f"Cannot delete setup: {exc}", type="negative")

    def changed(_):
        state["revision"] += 1
        state["configuration_revision"] += 1
        state["stale"] = True
        evaluate_button.disable()
        status.set_text("Updating floor and resetting arrangement…")
        revision = state["configuration_revision"]
        ui.timer(1.0, lambda: prepare_form(automatic=True) if revision == state["configuration_revision"] else None, once=True)

    for control in (preset, size, aspect, width, length, halls, *counts.values()):
        control.on_value_change(changed)

    def redraw():
        if state["spec"] and state["candidate"]:
            shapes, _ = footprints(state["spec"], state["candidate"], state["request"]["size"], settings)
            canvas.send(state["spec"], shapes)
            status.set_text(f'Floor {state["spec"].floor.width} × {state["spec"].floor.length} · {len(shapes)} rooms')
            save()

    def move(event):
        if state["stale"]:
            return
        entry = next((r for r in state["candidate"] if r["room_id"] == event["room_id"]), None)
        if entry:
            entry.update(x=event["x"], y=event["y"])
            state["revision"] += 1
            if room_pick.value == entry["room_id"]:
                load_room(entry["room_id"])
            save()

    def load_room(room_id):
        entry = next((r for r in state["candidate"] or [] if r["room_id"] == room_id), None)
        if entry:
            state["loading_room"] = True
            state["room_revision"] += 1
            try:
                _load_room(entry, room_id)
            finally:
                state["loading_room"] = False

    def _load_room(entry, room_id):
            xpos.set_value(entry["x"])
            ypos.set_value(entry["y"])
            orientation.set_value(entry.get("orientation"))
            room = next(room for room in state["spec"].rooms if str(room.id) == room_id)
            hall_length.options = (eligible_hallway_lengths(room, state["request"]["size"], settings)
                                   if room.room_type.value == "hallway" else [])
            hall_length.update()
            hall_length.set_value(entry.get("length"))
            if room.room_type.value in ("hallway", "veranda"):
                orientation.enable()
            else:
                orientation.disable()
            if room.room_type.value == "hallway":
                hall_length.enable()
            else:
                hall_length.disable()

    room_pick.on_value_change(lambda event: load_room(event.value))

    def apply_room(quiet=False):
        if state["running"] or state["stale"] or not state["spec"]:
            return False
        previous = deepcopy(state["candidate"])
        try:
            entry = next(r for r in state["candidate"] if r["room_id"] == room_pick.value)
            entry.update(x=float(xpos.value), y=float(ypos.value))
            if "orientation" in entry:
                entry["orientation"] = orientation.value
            if "length" in entry:
                entry["length"] = hall_length.value
            redraw()
            state["revision"] += 1
            return True
        except (ValueError, TypeError, StopIteration) as exc:
            state["candidate"] = previous
            if not quiet:
                ui.notify(str(exc), type="negative")
            return False

    def room_changed(_):
        if state["loading_room"]:
            return
        state["revision"] += 1
        state["room_revision"] += 1
        revision = state["room_revision"]
        ui.timer(.4, lambda: apply_room(quiet=True) if revision == state["room_revision"] else None, once=True)

    for control in (xpos, ypos, orientation, hall_length):
        control.on_value_change(room_changed)

    def prepare_form(automatic=False):
        nonlocal settings
        if state["running"]:
            return
        state["stale"] = True
        evaluate_button.disable()
        try:
            request = deepcopy(choices[preset.value])
            request["size"] = size.value
            request["aspect_ratio"] = aspect.value
            request["floor_limits"] = {"max_width": width.value, "max_length": length.value}
            original_rooms = request["rooms"]
            request["rooms"] = []
            for kind, field in counts.items():
                if field.value is None or int(field.value) != field.value or field.value < 0:
                    raise ValueError("Room counts must be nonnegative whole numbers")
                existing = [r for r in original_rooms if r["room_type"] == kind]
                count = int(field.value)
                request["rooms"].extend(existing[:count])
                request["rooms"].extend({"room_type": kind} for _ in range(max(0, count - len(existing))))
            if halls.value is None or int(halls.value) != halls.value:
                raise ValueError("Hallway count must be a whole number")
            current_settings = read_settings()
            spec = prepare(request, int(halls.value), current_settings)
            candidate = initial_candidate(spec, current_settings)
            settings = current_settings
            state.update(request=request, template=preset.value, hallways=int(halls.value),
                         spec=spec, candidate=candidate, stale=False)
            state["revision"] += 1
            state["configuration_revision"] += 1
            room_pick.options = [str(r.id) for r in spec.rooms]
            room_pick.update()
            room_pick.set_value(str(spec.rooms[0].id))
            load_room(room_pick.value)
            redraw()
            evaluate_button.enable()
            if not automatic:
                ui.notify("New arrangement prepared")
        except (ValueError, TypeError, KeyError, RuntimeError) as exc:
            status.set_text(f"Cannot prepare floor: {exc}")
            if not automatic:
                ui.notify(str(exc), type="negative")

    def preset_changed(event):
        request = choices[event.value]
        size.set_value(request["size"])
        aspect.set_value(str(request["aspect_ratio"]))
        width.set_value(request["floor_limits"]["max_width"])
        length.set_value(request["floor_limits"]["max_length"])
        for kind, field in counts.items():
            field.set_value(sum(r["room_type"] == kind for r in request["rooms"]))

    preset.on_value_change(preset_changed)

    def randomize():
        if state["spec"] and not state["running"] and not state["stale"]:
            state["candidate"] = random_candidate(state["spec"], state["candidate"], None)
            state["revision"] += 1
            redraw()
            load_room(room_pick.value)

    async def execute():
        if state["running"] or state["stale"] or not state["spec"]:
            return
        if not apply_room():
            return
        state["room_revision"] += 1
        state["running"] = True
        revision = state["revision"]
        prepared = state["spec"]
        evaluate_button.disable()
        try:
            canvas_rooms = await ui.run_javascript(
                f"getHtmlElement({canvas.element.id})._data.rooms.map(r => "
                "({room_id:r.id,x:r.x,y:r.y}))", timeout=5)
            positions = {room["room_id"]: room for room in canvas_rooms}
            for entry in state["candidate"]:
                entry.update(x=positions[entry["room_id"]]["x"], y=positions[entry["room_id"]]["y"])
            candidate = deepcopy(state["candidate"])
            started = perf_counter()
            envelope = {"specification_id": prepared.identity, "points": candidate}
            effective_settings, system = read_settings(), system_settings()
            if prepared.identity != specification_identity(prepared.specification, prepared.size, effective_settings, system):
                raise ValueError("Configuration changed. Prepare the arrangement again.")
            with activity.work():
                result = await run.io_bound(evaluate, prepared, envelope, False, effective_settings)
                elapsed = perf_counter() - started
                if revision != state["revision"]:
                    ui.notify("Configuration changed during evaluation. Prepare and evaluate again.", type="warning")
                    return
                save()
                saved = await run.io_bound(save_evaluation, {
                    "request": deepcopy(state["request"]), "hallways": state["hallways"],
                    "settings": effective_settings, "system": system,
                }, {
                    "result": result, "elapsed": elapsed, **envelope,
                    "specification": to_jsonable(prepared.specification), "size": prepared.size,
                })
                ui.navigate.to(f'/experiments/t03a/results/{saved["id"]}')
        except Exception as exc:
            ui.notify(str(exc), type="negative")
        finally:
            state["running"] = False
            if state["stale"]:
                prepare_form(automatic=True)
            else:
                evaluate_button.enable()

    try:
        state["spec"] = prepare(state["request"], state["hallways"], settings)
        if state["candidate"] is None or saved.get("specification_id") != state["spec"].identity:
            state["candidate"] = initial_candidate(state["spec"], settings)
        room_pick.options = [str(r.id) for r in state["spec"].rooms]
        room_pick.update()
        room_pick.set_value(str(state["spec"].rooms[0].id))
        load_room(room_pick.value)
        redraw()
    except Exception as exc:
        status.set_text(str(exc))
        evaluate_button.disable()


async def result_page(evaluation_id):
    ui.dark_mode().enable()
    await ui.context.client.connected()
    saved = await run.io_bound(load_evaluation, evaluation_id)
    if not saved or saved["id"] != evaluation_id or "specification" not in saved:
        shell("T-03-A results", back_link="/experiments/t03a/configure")
        ui.label("This saved evaluation is unavailable.")
        return
    result = saved["result"]
    ui.add_head_html("""<style>
      .lab-result-grid { grid-template-columns: minmax(0, 1fr) minmax(400px, 480px) !important; }
      .lab-result-context .q-expansion-item__content { padding: 0 8px; }
      .t03a-finding { width:100%; padding:8px 10px; border-left:3px solid #75beff;
        background:#292d32; border-radius:4px; gap:2px; overflow-wrap:anywhere; }
    </style>""")
    views = ("Summary", "Clearance", "Occupancy & distribution", "Adjacency", "Circulation & traffic")
    workspace = ResultWorkspace("T-03-A evaluation", back_link="/experiments/t03a/configure",
                                views=views, default="Summary")
    with workspace.controls:
        ui.label(f'Score {result["score"]:.1f} / 100').classes("text-h5")
        ui.label(f'Critical {result["critical_contribution"]:.1f} / 60')
        ui.label(f'Functional {result["functional_contribution"]:.1f} / 40')
        ui.label(f'Evaluation time {saved["elapsed"]:.3f} s').classes("text-sm lab-muted")
        action_button("Generation comparison", role="main",
                      on_click=lambda: ui.navigate.to(f"/experiments/t03a/comparison/{evaluation_id}"))
    with workspace.main("Summary"):
        ui.label("Evaluation summary").classes("text-h6")
        rows = [{"name": name.replace("_", " ").title(),
                 "critical": "N/A" if item["critical"] is None else f'{item["critical"]:.1f}',
                 "functional": "N/A" if item["functional"] is None else f'{item["functional"]:.1f}',
                 "critical_points": f'{item["critical_contribution"]:.1f}',
                 "functional_points": f'{item["functional_contribution"]:.1f}'}
                for name, item in result["evaluators"].items()]
        ui.table(columns=[{"name": key, "label": label, "field": key, "align": "left"}
                          for key, label in (("name", "Evaluator"), ("critical", "Critical / 100"),
                                             ("functional", "Functional / 100"),
                                             ("critical_points", "Critical points"),
                                             ("functional_points", "Functional points"))],
                 rows=rows, row_key="name", pagination=0).classes("w-full")
        ui.label("Findings").classes("text-h6")
        findings = []
        if result["area_shortfall"]:
            findings.append(f'Nominal area shortfall: {result["area_shortfall"]:.1f}')
        findings.extend(f'{x["room_id"]}: hallway length {x["length"]:.1f}, reference {x["reference"]:.1f}'
                        for x in result["hallway_span_findings"])
        findings.extend(f'{x["room_id"]}: prohibited zone' for x in result["evaluators"]["zone"]["details"])
        findings.extend(f'{x["room_id"]}: {x["rule"]} ({x["score"]:.1f} / 100)'
                        for x in result["evaluators"]["clearance"]["details"]["findings"])
        findings.extend(f'{x["room_id"]}: adjacency opportunity {x["score"]:.1f} / 100'
                        for x in result["evaluators"]["adjacency"]["details"])
        findings.extend(f'{x["room_id"]}: overlap {x["overlap"]:.0%}, overflow {x["overflow"]:.0%}'
                        for x in result["evaluators"]["occupancy"]["details"] if x["score"] < 99.9)
        findings.extend(f'{x["source"]} to {x["target"]}: unreachable'
                        for x in result["evaluators"]["circulation"]["details"]["routes"] if x["path"] is None)
        for finding in findings:
            ui.label(finding).classes("text-sm")
        if not findings:
            ui.label("No findings.").classes("lab-muted")
    explanations = {
        "Clearance": "Red footprints have clearance findings. Hover for room details.",
        "Occupancy & distribution": "Red footprints have overlap or overflow. Green footprints meet occupancy thresholds.",
        "Adjacency": "Dashed lines show target relationships with less than full adjacency opportunity.",
        "Circulation & traffic": "Lines connect rooms in reachable routes. Blue indicates public and purple private traffic.",
    }
    for view in views[1:]:
        with workspace.main(view).classes("w-full h-full"):
            ui.label(explanations[view]).classes("text-sm lab-muted")
            ui.plotly(evaluation_figure(saved, view)).props(':config="{scrollZoom: true, responsive: true}"').classes("w-full grow").style("min-height: 480px")
        with workspace.context(view):
            names = {"Clearance": ("clearance",), "Occupancy & distribution": ("occupancy", "distribution"),
                     "Adjacency": ("adjacency",), "Circulation & traffic": ("circulation", "traffic")}[view]
            for name in names:
                item = result["evaluators"][name]
                ui.label(name.replace("_", " ").title()).classes("text-base font-semibold")
                for category in ("critical", "functional"):
                    value = item[category]
                    ui.label(f'{category.title()}: {value:.1f} / 100' if value is not None else f'{category.title()}: N/A')
            if view == "Occupancy & distribution":
                details = result["evaluators"]["distribution"]["details"]
                ui.label(f'Maximum gap diameter: {details["maximum_gap_diameter"]:.1f}')
                ui.label(f'Deep gap ratio: {details["deep_gap_ratio"]:.1%}')
                with ui.expansion("Room occupancy", value=True).classes("w-full"):
                    for room in result["evaluators"]["occupancy"]["details"]:
                        ui.label(f'{room["room_id"]}: {room["score"]:.1f} / 100').classes("font-medium")
                        ui.label(f'Overlap {room["overlap"]:.1%} - Overflow {room["overflow"]:.1%}').classes("text-sm lab-muted")
            if view == "Clearance":
                details = result["evaluators"]["clearance"]["details"]
                with ui.expansion("Clearance findings", value=True).classes("w-full"):
                    if not details["findings"]:
                        ui.label("No clearance findings.").classes("lab-muted")
                    for finding in details["findings"]:
                        ui.label(f'{finding["room_id"]}: {finding["rule"]}').classes("font-medium")
                        ui.label(f'Score {finding["score"]:.1f} / 100').classes("text-sm lab-muted")
                with ui.expansion("Directional measurements").classes("w-full"):
                    for measurement in details["length_measurements"]:
                        ui.label(f'{measurement["room_id"]} - {measurement["direction"]}').classes("font-medium")
                        ui.label(f'Longest clear span {measurement["longest"]:.1f} / {measurement["effective_target"]:.1f} units').classes("text-sm lab-muted")
            if view == "Adjacency":
                findings = result["evaluators"]["adjacency"]["details"]
                with ui.expansion("Required relationships", value=True).classes("w-full"):
                    relations = [relation for relation in saved["specification"]["room_relations"]
                                 if relation["strength"] == "hard"]
                    if not relations:
                        ui.label("No required relationships.").classes("lab-muted")
                    for relation in sorted(relations, key=lambda rel: not any(
                            item["room_id"] == rel["source_room_id"]
                            and item["targets"] == rel["target_room_ids"] for item in findings)):
                        room = relation["source_room_id"]
                        finding = next((item for item in findings
                                        if item["room_id"] == room
                                        and item["targets"] == relation["target_room_ids"]), None)
                        with ui.column().classes("t03a-finding"):
                            ui.label(room).classes("font-medium")
                            ui.label("Targets: " + ", ".join(relation["target_room_ids"])).classes("text-sm")
                            policy = relation["match_policy"].upper()
                            text = (f'{policy} targets - opportunity {finding["score"]:.1f} / 100'
                                    if finding else f"{policy} targets - no adjacency finding")
                            ui.label(text).classes("text-sm lab-muted")
            if view == "Circulation & traffic":
                routes = result["evaluators"]["circulation"]["details"]["routes"]
                with ui.expansion("Routes", value=True).classes("w-full"):
                    if not routes:
                        ui.label("No applicable routes.").classes("lab-muted")
                    for route in sorted(routes, key=lambda item: item["score"]):
                        with ui.column().classes("t03a-finding"):
                            ui.label(f'{route["source"]} to {route["target"]}').classes("font-medium")
                            path = route["path"]
                            if path:
                                ui.label(f'{route["traffic"].title()} - score {route["score"]:.1f} / 100').classes("text-sm")
                                ui.label(f'Distance {path["distance"]:.1f} units - connection quality {path["quality"]:.1f} / 100').classes("text-sm lab-muted")
                                ui.label("Via " + " → ".join(path["rooms"])).classes("text-sm lab-muted")
                            else:
                                ui.label(f'{route["traffic"].title()} - unreachable').classes("text-sm text-negative")
                with ui.expansion("Hallway traffic", value=True).classes("w-full"):
                    traffic = result["evaluators"]["traffic"]["details"]
                    if not traffic:
                        ui.label("No hallway traffic data.").classes("lab-muted")
                    for name, info in traffic.items():
                        ui.label(f'{name}: {info["classification"]}').classes("font-medium")
                        ui.label(f'Public route weight {info["public"]:.2f} - private route weight {info["private"]:.2f}').classes("text-sm lab-muted")


async def comparison_page(evaluation_id):
    install_floor_plan()
    ui.dark_mode().enable()
    await ui.context.client.connected()
    shell("T-03-A ? Generation comparison", back_link=f"/experiments/t03a/results/{evaluation_id}")
    saved = await run.io_bound(load_evaluation, evaluation_id)
    if not saved or saved["id"] != evaluation_id or "specification" not in saved:
        ui.label("This saved evaluation is unavailable.")
        return
    tab_storage = app.storage.tab
    tab_id = ui.context.client.tab_id
    ui.add_head_html("""<style>
    .comparison-workspace {display:flex; flex-wrap:nowrap; height:calc(100vh - 150px); align-items:stretch}
    .comparison-plan {flex:1; min-width:0; height:100%; overflow:hidden; flex-wrap:nowrap}
    .comparison-content {flex:1; min-height:0; overflow-y:auto; width:100%}
    .comparison-plan .ma1-canvas-shell {width:100%; height:calc(100vh - 280px); min-height:480px}
    .comparison-controls {width:460px; max-width:45%; height:100%; overflow-y:auto; overflow-x:hidden; padding:0 12px 20px}
    .comparison-mode {display:flex; flex-wrap:nowrap; align-items:center; width:100%}
    .comparison-mode .q-checkbox {flex:1; min-width:0}
    .comparison-mode .q-field {width:80px; flex:none}
    .comparison-fields {display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px 12px; width:100%}
    </style>""")
    with ui.row().classes("w-full comparison-workspace"):
        with ui.column().classes("comparison-plan"):
            with ui.tabs().classes("w-full") as result_tabs:
                summary_tab = ui.tab("Summary")
                plan_tab = ui.tab("Floor plans")
            with ui.tab_panels(result_tabs, value=summary_tab).classes("comparison-content"):
                with ui.tab_panel(summary_tab).classes("w-full"):
                    with ui.column().classes("w-full") as output:
                        ui.label("Run a comparison to see results.").classes("lab-muted")
                with ui.tab_panel(plan_tab).classes("w-full"):
                    selected = ui.select({}, label="Generation run").classes("w-full")
                    plan_view = ui.column().classes("w-full")
                    with plan_view:
                        ui.label("Run a comparison to view floor plans.").classes("lab-muted")
                    details = ui.column().classes("w-full")
        with ui.column().classes("comparison-controls"):
            ui.label("Generation Comparison").classes("text-h5")
            defaults = system_settings()["floor_plan_solver"]["initial"]["solver"]
            counts = {}
            with ui.column().classes("w-full gap-1"):
                for mode in MODES:
                    with ui.row().classes("comparison-mode"):
                        enabled = ui.checkbox(mode, value=mode == "Hint Guided + Zoning").props("dense")
                        count = ui.number("Runs", value=1, min=1, max=100, step=1).props("dense")
                        counts[mode] = (enabled, count)
            with ui.element("div").classes("comparison-fields"):
                limit = ui.number("Initial time limit (seconds)", value=defaults["max_time_seconds"], min=0.01).classes("w-full")
                workers = ui.number("Workers (0 = automatic)", value=defaults["num_search_workers"], min=0, max=256, step=1).classes("w-full")
                rounds = ui.number("Refinement rounds", value=0, min=0, max=5, step=1).classes("w-full")
                choice = ui.select(["a", "b"], value="a", label="Refinement profile").classes("w-full")
                seed = ui.number("Base seed", value=defaults["random_seed"] if defaults["random_seed"] is not None else 42, min=0, step=1).classes("w-full")
            budget = ui.label()
            status = ui.label()
            progress = ui.linear_progress(value=0).classes("w-full")
            running_experiment = {"value": None}
            current_selection = {"value": None}
            selection_changed = {"manual": False, "updating": False}
            progress_state = {}

            def options():
                def integer(value, name):
                    if value is None or int(value) != value:
                        raise ValueError(f"{name} must be a whole number")
                    return int(value)
                return {"counts": {name: integer(field.value, "Runs") if toggle.value else 0
                                   for name, (toggle, field) in counts.items()},
                        "time_limit": limit.value, "workers": integer(workers.value, "Workers"),
                        "refinement_rounds": integer(rounds.value, "Refinement rounds"),
                        "refinement_choice": choice.value, "seed": integer(seed.value, "Seed")}

            def update_budget(_=None):
                try:
                    opts = options()
                    total = sum(opts["counts"].values())
                    budget.set_text(f"Requested runs: {total} - Initial solver budget: {total * float(opts['time_limit']):.1f} seconds")
                except (ValueError, TypeError):
                    budget.set_text("Enter valid generation settings")

            for toggle, field in counts.values():
                toggle.on_value_change(update_budget)
                field.on_value_change(update_budget)
            limit.on_value_change(update_budget)
            update_budget()

            def render(experiment):
                output.clear()
                with output:
                    summaries = [{"mode": name, **aggregate([r for r in experiment["runs"] if r["mode"] == name])}
                                 for name, count in experiment["options"]["counts"].items() if count]
                    keys = list(summaries[0]) if summaries else []
                    ui.table(columns=[{"name": k, "label": k.replace("_", " ").title(), "field": k}
                                      for k in keys], rows=summaries, row_key="mode").classes("w-full")
                    for key, title in (("feasibility_rate", "Feasibility rate"),
                                       ("valid_rate", "Critical validation pass rate"),
                                       ("first_mean", "Mean time to first feasible solution")):
                        chart = go.Figure(go.Bar(x=[r["mode"] for r in summaries], y=[r[key] for r in summaries]))
                        chart.update_layout(title=title)
                        ui.plotly(chart).classes("w-full")
                    for title, values in (
                        ("Floor plan scores", lambda row: ((row["outcome"].get("evaluation") or {}).get("result") or {}).get("total_score")),
                        ("Generation duration (seconds)", lambda row: row["duration"]),
                    ):
                        chart = go.Figure()
                        for summary in summaries:
                            samples = [values(row) for row in experiment["runs"] if row["mode"] == summary["mode"]]
                            chart.add_trace(go.Box(name=summary["mode"], y=[v for v in samples if v is not None], boxpoints="all"))
                        chart.update_layout(title=title)
                        ui.plotly(chart).classes("w-full")
                running_experiment["value"] = experiment
                labels = {str(i): f'{r["mode"]} - Run {r["index"]} - Seed {r["seed"]} - {r["outcome"]["status"]}'
                          for i, r in enumerate(experiment["runs"])}
                selected.options = labels
                selected.update()
                if current_selection["value"] not in labels or not selection_changed["manual"]:
                    current_selection["value"] = next(
                        (str(i) for i, row in reversed(list(enumerate(experiment["runs"])))
                         if row["outcome"].get("floor_plan")),
                        next(reversed(labels), None),
                    )
                selection_changed["updating"] = True
                selected.set_value(current_selection["value"])
                selection_changed["updating"] = False
                inspect_selection(current_selection["value"])

            def inspect_selection(value):
                details.clear()
                plan_view.clear()
                experiment = running_experiment["value"]
                if value is None or experiment is None:
                    with plan_view:
                        ui.label("No runs available yet.").classes("lab-muted")
                    return
                row = experiment["runs"][int(value)]
                try:
                    row = read_case(experiment["run_id"], int(value))
                    outcome = row["outcome"]
                except (OSError, ValueError, KeyError):
                    with plan_view:
                        ui.label("This run's details are unavailable.").classes("lab-muted")
                    return
                with plan_view:
                    if outcome.get("floor_plan"):
                        plan = outcome["floor_plan"]
                        snapshot = row["configuration"]
                        document = {
                            "specification": snapshot["input"]["specification"],
                            "project_units_per_meter": snapshot["configuration"]["project_units_per_meter"],
                        }
                        label = f'{row["mode"]} - Run {row["index"]}'
                        canvas = FloorPlanCanvas()
                        canvas.show_geometry(floor_plan_payload(plan, document, label, "No floor plan"))
                        action_button("Fit view", on_click=lambda: canvas.camera("fit"))
                    else:
                        ui.label("No floor plan was generated for this run.").classes("lab-muted")
                with details:
                    ui.label(f'{row["mode"]} - Run {row["index"]} - Seed {row["seed"]} - {outcome["status"]}')
                    ui.label(f'Duration {row["duration"]:.2f} s')
                    with ui.expansion("Run details").classes("w-full"):
                        ui.json_editor({"content": {"json": {k: v for k, v in outcome.items() if k != "floor_plan"}}}).classes("w-full")

            def choose_run(event):
                if selection_changed["updating"]:
                    return
                current_selection["value"] = event.value
                selection_changed["manual"] = True
                inspect_selection(event.value)

            selected.on_value_change(choose_run)

            def sync_job():
                job = JOBS.get(tab_id)
                experiment = job["experiment"] if job else tab_storage.get("t03a_comparison")
                if not experiment or experiment.get("evaluation", {}).get("id") != evaluation_id:
                    return
                total = sum(experiment["options"]["counts"].values())
                complete = len(experiment["runs"])
                marker = (complete, experiment["status"], experiment.get("error"))
                if progress_state.get("marker") != marker:
                    progress_state["marker"] = marker
                    render(experiment)
                    progress.set_value(complete / total if total else 0)
                    if not job and experiment["status"] == "completed" and any(
                        row["outcome"].get("floor_plan") for row in experiment["runs"]
                    ):
                        result_tabs.set_value(plan_tab)
                active = job is not None
                generate_button.set_enabled(not active)
                cancel_button.set_enabled(active)
                message = job.get("current") if job else experiment["status"].title()
                duration = experiment.get("duration", 0)
                if job:
                    duration = perf_counter() - job["started"]
                status.set_text(f'{message or "Starting"} - {complete} / {total} runs - {duration:.1f} s')
                if experiment.get("error"):
                    status.set_text(status.text + f' - {experiment["error"]}')

            async def generate():
                if tab_id in JOBS:
                    return
                try:
                    experiment = prepare_experiment(saved, read_settings(), options())
                except (ValueError, TypeError, KeyError) as exc:
                    ui.notify(str(exc), type="negative")
                    return
                current_selection["value"] = None
                selection_changed["manual"] = False
                generate_button.disable()
                try:
                    with activity.work():
                        await execute_experiment(tab_id, tab_storage, experiment)
                except RuntimeError as exc:
                    ui.notify(str(exc), type="negative")
                    generate_button.enable()

            def cancel_comparison():
                job = JOBS.get(tab_id)
                if job:
                    job["cancel"].set()
                    status.set_text("Cancelling after the current solver stage...")

            with ui.row():
                action_button("Edit candidate", role="general", on_click=lambda: ui.navigate.to("/experiments/t03a/configure"))
                generate_button = action_button("Run comparison", role="main", on_click=generate)
                cancel_button = action_button("Cancel", role="general", on_click=cancel_comparison)
                cancel_button.disable()
            previous = tab_storage.get("t03a_comparison")
            if not previous or previous.get("evaluation", {}).get("id") != evaluation_id:
                previous = await run.io_bound(latest_comparison, evaluation_id)
                if previous:
                    tab_storage["t03a_comparison"] = previous
            if previous and previous.get("evaluation", {}).get("id") == evaluation_id:
                if previous.get("status") == "running" and tab_id not in JOBS:
                    previous = deepcopy(previous)
                    previous["status"] = "interrupted"
                    tab_storage["t03a_comparison"] = previous
                opts = previous["options"]
                for mode, (toggle, field) in counts.items():
                    toggle.set_value(opts["counts"][mode] > 0)
                    field.set_value(max(1, opts["counts"][mode]))
                limit.set_value(opts["time_limit"])
                workers.set_value(opts["workers"])
                rounds.set_value(opts["refinement_rounds"])
                choice.set_value(opts["refinement_choice"])
                seed.set_value(opts["seed"])
                update_budget()
            ui.timer(0.5, sync_job)
            sync_job()
