"""Focused result inspection for the independent M-A-2 opening stage."""
from collections import Counter
from math import hypot

from nicegui import ui

from fpg_lab.ui.components import action_button, json_panel

from fpg_lab.experiments.m_series.plan_view import ResultCanvas
from fpg_lab.ui.visualization.openings import OPENING_STYLE, opening_category

from .openings import OPENING_STAGE


def reachable_rooms(plan):
    """Graph reachability from the selected main entrance (not swing clearance)."""
    edges: dict[str, set[str]] = {}
    reachable: set[str] = set()
    for opening in plan.get("openings", ()):
        if opening["opening_type"] != "door":
            continue
        ids = opening.get("connected_room_ids", ())
        if opening.get("purpose") == "main_entrance":
            reachable.update(ids)
        if len(ids) == 2:
            a, b = ids
            edges.setdefault(a, set()).add(b)
            edges.setdefault(b, set()).add(a)
    pending = list(reachable)
    while pending:
        for neighbor in edges.get(pending.pop(), ()):
            if neighbor not in reachable:
                reachable.add(neighbor)
                pending.append(neighbor)
    return reachable


class OpeningView:
    def __init__(self, workspace):
        self.selected = None
        with workspace.main("Openings").classes("ma1-result-pane"):
            with ui.row().classes("w-full items-center justify-between gap-2"):
                with ui.column().classes("gap-0"):
                    ui.label("Opening layout").classes("text-base font-semibold")
                    self.caption = ui.label().classes("text-xs lab-muted")
                with ui.row().classes("items-center gap-2"):
                    for label, layer in (("Doors", "doors"), ("Passages", "passages"), ("Windows", "windows")):
                        toggle = ui.checkbox(label, value=True).props("dense")
                        toggle.on_value_change(lambda event, layer=layer: self.canvas.set_layer(layer, event.value))
                    for icon, action, label in (
                        ("remove", "out", "Zoom out"), ("add", "in", "Zoom in"),
                        ("fit_screen", "fit", "Fit floor"),
                    ):
                        action_button(icon=icon, role="subtle", on_click=lambda action=action: self.canvas.camera(action)).props(
                            f'dense aria-label="{label}"').tooltip(label)
            self.canvas = ResultCanvas()
            with ui.row().classes("w-full items-center gap-x-4 gap-y-1 flex-wrap"):
                for key, (label, color) in OPENING_STYLE.items():
                    with ui.row().classes("items-center gap-1"):
                        ui.label("═" if key == "window" else "┄" if key == "cased" else "━").style(f"color: {color}")
                        ui.label(label).classes("text-xs lab-muted")
                ui.label("Hover to inspect · Wheel to zoom").classes("text-xs lab-muted")
        with workspace.context("Openings"):
            self.inspector = ui.column().classes("w-full gap-2")

    def update(self, case, document, configuration):
        stages = case.get("stages", ()) if case else ()
        opening_stage = next((stage for stage in stages if stage["name"] == OPENING_STAGE), None)
        geometry_stage = next((stage for stage in stages if stage["name"] == "Post-process"), None)
        result = (opening_stage["data"].get("result") or {}) if opening_stage else {}
        diagnostics = (opening_stage["data"].get("details") or {}) if opening_stage else {}
        plan = result.get("floor_plan")
        geometry = (geometry_stage["data"].get("result") or {}).get("floor_plan") if geometry_stage else None
        status = result.get("status") or (case or {}).get("opening_status")
        policy = configuration.get("ma2", {}).get("opening_generation", {}).get("policy", {})
        if plan:
            message = "Door and window segments · no swing simulation"
        elif status == "running":
            message = "Solving openings · showing completed geometry"
        elif opening_stage:
            message = "No opening solution · showing completed geometry"
        elif "opening_generation" not in configuration.get("ma2", {}):
            message = "Historical run · opening generation was not enabled"
        else:
            message = "Waiting for post-processing and opening generation"
        self.caption.set_text(message)
        self.canvas.show_openings(plan or geometry, document, (case or {}).get("name"), message=message)
        self.inspector.clear()
        with self.inspector:
            ui.label("Opening generation").classes("text-sm font-semibold")
            color = "text-green-300" if status in ("optimal", "feasible") else (
                "text-rose-300" if status in ("infeasible", "model_invalid", "invalid_input", "error") else "text-amber-300"
            )
            ui.label((status or "Not run").replace("_", " ").capitalize()).classes(f"text-base font-semibold {color}")
            if opening_stage:
                ui.label(f"Stage time: {opening_stage.get('duration_ms', 0) / 1000:.2f} s").classes("text-xs lab-muted")
            if result.get("message"):
                ui.label(result["message"]).classes("text-xs whitespace-normal lab-muted")
            if plan is None:
                if opening_stage:
                    self._warnings(diagnostics)
                return

            rooms = {room["id"]: room for room in plan["rooms"]}
            openings = plan.get("openings", [])
            counts = Counter(opening_category(opening, rooms) for opening in openings)
            ui.separator()
            ui.label(f"{len(openings)} openings").classes("font-semibold text-sm")
            for key, (label, color) in OPENING_STYLE.items():
                with ui.row().classes("w-full items-center justify-between gap-2"):
                    ui.label(label).style(f"color: {color}").classes("text-sm")
                    ui.label(str(counts[key])).classes("font-medium tabular-nums")
            ui.separator()
            required_types = set(policy.get("required_access_room_types", (
                room["room_type"] for room in rooms.values()
            )))
            required = {room_id for room_id, room in rooms.items() if room["room_type"] in required_types}
            reached = reachable_rooms(plan) & required
            ui.label(f"Access: {len(reached)} / {len(required)} required rooms").classes(
                "text-sm font-semibold " + ("text-green-300" if reached == required else "text-rose-300"))
            if required - reached:
                ui.label(", ".join(rooms[room_id]["name"] for room_id in sorted(required - reached))).classes("text-xs text-rose-300")
            if not counts["back"]:
                ui.label("No secondary entrance selected").classes("text-xs text-amber-300")
            window_counts = Counter(
                room_id for opening in openings if opening["opening_type"] == "window"
                for room_id in opening.get("connected_room_ids", ())
            )
            targets = dict(policy.get("window_policies", ()))
            window_rooms = set(policy.get("window_room_types", ()))
            if window_rooms:
                with ui.expansion("Windows by room", value=False).props("dense").classes("w-full"):
                    for room_id, room in rooms.items():
                        if room["room_type"] not in window_rooms:
                            continue
                        target = targets.get(room["room_type"], {}).get("target_count", 1)
                        count = window_counts[room_id]
                        with ui.row().classes("w-full items-center justify-between gap-2"):
                            ui.label(room["name"]).classes("text-xs")
                            ui.label(f"{count} / {target}").classes(
                                "text-xs " + ("text-green-300" if count >= target else "text-amber-300"))
                    ui.label("Targets are optional; exposed wall and spacing rules still apply.").classes("text-xs lab-muted")
            if openings:
                labels: dict[str, str] = {}
                for opening in openings:
                    label = OPENING_STYLE[opening_category(opening, rooms)][0]
                    start, end = opening["start"], opening["end"]
                    width = hypot(end["x"] - start["x"], end["y"] - start["y"])
                    names = " / ".join(rooms.get(r, {}).get("name", str(r)) for r in opening["connected_room_ids"])
                    labels[str(opening["id"])] = f"{label} · {names} · {width:g} u"
                if self.selected not in labels:
                    self.selected = None
                picker = ui.select(labels, value=self.selected, label="Inspect opening", clearable=True).props("dense outlined").classes("w-full")

                def select(event):
                    self.selected = event.value
                    self.canvas.select_opening(self.selected)

                picker.on_value_change(select)
                self.canvas.select_opening(self.selected)
            self._warnings(diagnostics)

    @staticmethod
    def _warnings(diagnostics):
        issues = [issue for issue in diagnostics.get("issues", ()) if issue["code"] != "not_selected"]
        if issues:
            with ui.expansion(f"Placement warnings ({len(issues)})").props("dense").classes("w-full"):
                for message in dict.fromkeys(issue["message"] for issue in issues):
                    ui.label(message).classes("text-xs whitespace-normal text-amber-300")
        if diagnostics:
            json_panel("Opening diagnostics", diagnostics)
