"""Three-page T03-A workspace."""

from copy import deepcopy
from time import perf_counter
from typing import Any
from uuid import uuid4

from nicegui import app, run, ui

from fpg_lab.core.serialization import to_jsonable
from fpg_lab.ui.components import action_button, shell
from fpg_lab.visualization import figures

from .canvas import Canvas, install
from .evaluation import evaluate
from .geometry import eligible_hallway_lengths, footprints, initial_candidate, random_candidate
from .preparation import generate_evaluated, prepare, templates
from .settings import read_settings


async def start_page():
    ui.dark_mode().enable()
    shell("T-03-A · Hint map evaluation", back_link="/")
    ui.label("Evaluate a candidate arrangement using approximate room footprints.")
    action_button("Start", role="main", on_click=lambda: ui.navigate.to("/experiments/t03a/configure"))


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
            room_pick = ui.select({}, label="Room").classes("w-full")
            xpos = ui.number("X", value=0).classes("w-full")
            ypos = ui.number("Y", value=0).classes("w-full")
            orientation = ui.select(["horizontal", "vertical"], label="Orientation").classes("w-full")
            hall_length = ui.select([20, 30, 40, 50], label="Hallway length").classes("w-full")
            action_button("Random placement", role="general", on_click=lambda: randomize())
            evaluate_button = action_button("Evaluate", role="main", on_click=lambda: execute())

    def changed(_):
        app.storage.tab.pop("t03a_result", None)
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
            app.storage.tab.pop("t03a_result", None)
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
        app.storage.tab.pop("t03a_result", None)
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
        app.storage.tab.pop("t03a_result", None)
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
            app.storage.tab.pop("t03a_result", None)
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
            result = await run.io_bound(evaluate, prepared, envelope, False, read_settings())
            elapsed = perf_counter() - started
            if revision != state["revision"]:
                ui.notify("Configuration changed during evaluation. Prepare and evaluate again.", type="warning")
                return
            identifier = uuid4().hex
            save()
            app.storage.tab["t03a_result"] = {
                "id": identifier, "result": result, "elapsed": elapsed, **envelope,
                "specification": to_jsonable(prepared.specification), "size": prepared.size,
            }
            ui.navigate.to(f"/experiments/t03a/results/{identifier}")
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
            app.storage.tab.pop("t03a_result", None)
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
    shell("T-03-A · Results", back_link="/experiments/t03a/configure")
    saved = app.storage.tab.get("t03a_result")
    if not saved or saved["id"] != evaluation_id or "specification" not in saved:
        ui.label("This result is unavailable in this tab.")
        return
    result = saved["result"]
    ui.label(f'Score {result["score"]:.1f} / 100').classes("text-h4")
    ui.label(f'Critical {result["critical_contribution"]:.1f} / 60 · Functional {result["functional_contribution"]:.1f} / 40')
    ui.label(f'Evaluation time {saved["elapsed"]:.3f} s')
    rows = []
    for name, item in result["evaluators"].items():
        rows.append({"name": name.replace("_", " ").title(),
                     "critical": "N/A" if item["critical"] is None else f'{item["critical"]:.1f}',
                     "functional": "N/A" if item["functional"] is None else f'{item["functional"]:.1f}',
                     "critical_points": f'{item["critical_contribution"]:.1f}',
                     "functional_points": f'{item["functional_contribution"]:.1f}'})
    ui.table(columns=[{"name": "name", "label": "Evaluator", "field": "name", "align": "left"},
                      {"name": "critical", "label": "Critical / 100", "field": "critical"},
                      {"name": "functional", "label": "Functional / 100", "field": "functional"},
                      {"name": "critical_points", "label": "Critical points", "field": "critical_points"},
                      {"name": "functional_points", "label": "Functional points", "field": "functional_points"}],
             rows=rows, row_key="name", pagination=0).classes("w-full")
    with ui.expansion("Findings").classes("w-full"):
        if result["area_shortfall"]:
            ui.label(f'Nominal area shortfall {result["area_shortfall"]:.1f}')
        for finding in result["hallway_span_findings"]:
            ui.label(f'{finding["room_id"]} length {finding["length"]:.1f} exceeds the {finding["reference"]:.1f} cluster-span reference.')
        for finding in result["evaluators"]["zone"]["details"]:
            ui.label(f'{finding["room_id"]} is in a prohibited zone.')
        for finding in result["evaluators"]["clearance"]["details"]["findings"]:
            ui.label(f'{finding["room_id"]} {finding["rule"]} {finding["score"]:.1f} / 100')
        for finding in result["evaluators"]["adjacency"]["details"]:
            ui.label(f'{finding["room_id"]} adjacency opportunity {finding["score"]:.1f} / 100')
        for item in result["evaluators"]["occupancy"]["details"]:
            if item["score"] < 99.9:
                ui.label(f'{item["room_id"]} overlap {item["overlap"]:.0%}, overflow {item["overflow"]:.0%}')
        for route in result["evaluators"]["circulation"]["details"]["routes"]:
            if route["path"] is None:
                ui.label(f'{route["source"]} → {route["target"]} is unreachable.')
        for hall, item in result["evaluators"]["traffic"]["details"].items():
            ui.label(f'{hall}: {item["classification"]}')
    def current():
        return (app.storage.tab.get("t03a_result") or {}).get("id") == evaluation_id

    async def generate():
        nonlocal running
        if running or not current():
            return
        running = True
        generate_button.disable()
        output.clear()
        with output:
            status = ui.label("Generating floor plan…")
        started = perf_counter()
        try:
            outcome = await run.io_bound(generate_evaluated, saved, read_settings())
            if not current():
                status.set_text("Arrangement changed. Evaluate it again to generate a floor plan.")
                return
            attempts = outcome.get("attempts", [])
            solver_status = attempts[-1]["status"] if attempts else "unavailable"
            feasibility = {
                "feasible": "Feasible", "optimal": "Feasible (optimal)",
                "infeasible": "Infeasible", "unknown": "No feasible plan found within the limit",
            }.get(solver_status, f"Solver status: {solver_status}")
            status.set_text(f'{feasibility} · Generation {outcome["status"]} · {perf_counter() - started:.2f} s')
            with output:
                for key in ("error", "opening_error", "evaluation_error"):
                    error = outcome.get(key)
                    if error:
                        ui.label(error["message"]).classes("text-negative")
                if outcome.get("floor_plan") is not None:
                    ui.plotly(figures.floor_plan(to_jsonable(outcome["floor_plan"]))).classes("w-full")
        except Exception as exc:
            status.set_text(f"Generation could not run: {exc}")
        finally:
            running = False
            if current():
                generate_button.enable()

    running = False
    with ui.row():
        action_button("Edit candidate", role="general", on_click=lambda: ui.navigate.to("/experiments/t03a/configure"))
        generate_button = action_button("Generate Floor Plan", role="main", on_click=generate)
    output = ui.column().classes("w-full")
