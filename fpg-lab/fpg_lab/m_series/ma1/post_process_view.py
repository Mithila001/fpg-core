"""M-A-1-local post-process inspection; all measurements come from the saved trace."""
from collections import Counter

from nicegui import ui

from fpg_lab.ui.components import action_button
from .canvas import ResultCanvas


class PostProcessView:
    def __init__(self, workspace):
        self.case = None
        self.document = None
        with workspace.main("Post Process").classes("ma1-result-pane"):
            with ui.row().classes("w-full items-center justify-between"):
                self.title = ui.label("Post Process").classes("text-base font-semibold")
                with ui.row().classes("items-center gap-2"):
                    self.grid = ui.checkbox("Grid", value=True).props("dense")
                    for icon, action in (("remove", "out"), ("add", "in"), ("fit_screen", "fit")):
                        action_button(icon=icon, role="subtle",
                                      on_click=lambda action=action: self.canvas.camera(action)).props("dense")
            self.canvas = ResultCanvas()
            ui.label("Wheel to zoom · Drag to pan · Hover for details").classes("text-xs lab-muted")
        with workspace.context("Post Process"):
            self.phase = ui.toggle(["Before", "After"], value="Before").props("dense no-caps").classes("w-full")
            self.mode = ui.radio(["Room flexibility", "Targets & walls", "Candidates", "Applied repairs"],
                                 value="Targets & walls").props("dense").classes("w-full")
            self.info = ui.column().classes("w-full gap-1")
        self.phase.on_value_change(lambda _: self.render())
        self.mode.on_value_change(lambda _: self.render())
        self.grid.on_value_change(lambda event: self.canvas.set_layer("grid", event.value))

    def update(self, case, document):
        self.case, self.document = case, document
        self.render()

    def render(self):
        stages = (self.case or {}).get("stages", [])
        index = next((i for i, stage in enumerate(stages) if stage["name"] == "Post-process"), None)
        self.info.clear()
        if index is None or index == 0:
            self.canvas.show_repair(None, self.document, None, [], {})
            with self.info:
                ui.label("No completed post-process stage.").classes("text-sm lab-muted")
            return
        post = stages[index]["data"]
        before = stages[index - 1]["data"]
        outcome = next((entry.get("outcome") or {} for entry in (post.get("details") or {}).get("executions", [])
                        if entry["processor_id"] == "wall_extension"), {})
        diagnostics = outcome.get("diagnostics", [])
        phase = self.phase.value.lower()
        before_plan = (before.get("result") or {}).get("floor_plan") or {}
        after_plan = (post.get("result") or {}).get("floor_plan") or {}
        plan = before_plan if phase == "before" else after_plan
        if not plan:
            self.canvas.show_repair(None, self.document, None, [], {})
            return
        names = {r["id"]: r.get("name", r["id"])
                 for r in [*before_plan.get("rooms", []), *after_plan.get("rooms", [])]}
        overlays = []
        flexibility = {}
        rows = []
        mode = self.mode.value
        self.title.set_text(f"Post Process · {self.phase.value}")

        def overlay(geometry, color, label, detail, dashed=False):
            if geometry:
                overlays.append(dict(ring=geometry, color=color, label=label,
                                     detail=detail, dashed=dashed))

        redirects = after_plan.get("identity_redirects") or {}
        merged_ids = set(redirects) | set(redirects.values()) if phase == "after" else set()
        if mode == "Room flexibility":
            for entry in diagnostics:
                metrics = entry.get("metrics") or {}
                if (entry["kind"] == "room_flexibility" and metrics.get("phase") == phase
                        and entry["room_id"] not in merged_ids):
                    flexibility[entry["room_id"]] = metrics
        elif mode == "Targets & walls":
            kind = "problem" if phase == "before" else "remaining_problem"
            for i, entry in enumerate((e for e in diagnostics if e["kind"] == kind), 1):
                label = f"{i}. {entry['detail'].replace('_', ' ').title()}"
                metrics = entry.get("metrics") or {}
                detail = f"{metrics['area']:.1f} u²" if "area" in metrics else entry["detail"]
                overlay(entry.get("geometry"), "#f38ba8", label, detail)
                for ident, wall in entry.get("shared_walls", []):
                    overlay(wall, "#75beff", names.get(ident, ident), label, True)
                rows.append((label, ", ".join(names.get(ident, ident)
                                               for ident in entry.get("associated_room_ids", []))))
        else:
            kind = "candidate" if mode == "Candidates" else "accepted"
            selected = [e for e in diagnostics if e["kind"] == kind]
            if kind == "candidate":
                # Display only a few complete alternatives from the recorded search.
                if phase == "before":
                    selected = [e for e in selected if (e.get("metrics") or {}).get("iteration", 0) == 0]
                groups = {}
                for index, entry in enumerate(selected):
                    metrics = entry.get("metrics") or {}
                    groups.setdefault(metrics.get("transaction", f"legacy-{index}"), []).append(entry)
                ranked = sorted(groups.values(), key=lambda group: (group[0].get("metrics") or {}).get("score", 0), reverse=True)
                selected = [entry for group in ranked[:5] for entry in group]
            seen = set()
            for entry in selected:
                ident = entry.get("room_id")
                metrics = entry.get("metrics") or {}
                key = (ident, tuple(entry.get("bounds") or ()))
                if key in seen:
                    continue
                seen.add(key)
                label = names.get(ident, ident or "Repair")
                score = metrics.get("score")
                detail = (f"Score {score:.3f} · Iteration {metrics.get('iteration', 0) + 1}"
                          if isinstance(score, (int, float)) else entry.get("detail", ""))
                overlay(entry.get("geometry"), "#75beff" if kind == "candidate" else "#57c78a", label, detail)
                for _, wall in entry.get("shared_walls", []):
                    overlay(wall, "#dcdcaa", label, "Expansion contact wall", True)
                wall_score = metrics.get("wall_score")
                if isinstance(wall_score, (float, int)):
                    detail += f" · Wall {wall_score*100:.0f}/100"
                rows.append((label, detail))

        self.canvas.show_repair(plan, self.document, (self.case or {}).get("name"), overlays, flexibility)
        with self.info:
            metrics = outcome.get("metrics") or {}
            ui.label(f"Evaluated {metrics.get('candidates_evaluated', 0)} · Modified {metrics.get('rooms_modified', 0)}").classes("text-sm")
            ui.label(str(metrics.get("termination", "No repair trace"))).classes("text-xs lab-muted")
            if "remaining_problems" in metrics:
                ui.label(f"Remaining problems: {metrics['remaining_problems']}").classes("text-sm")
            ui.separator()
            if mode == "Room flexibility":
                ui.label("Area headroom and room preference; walls are evaluated separately.").classes("text-xs lab-muted")
                if merged_ids:
                    ui.label("Merged hallway components are omitted from the after flexibility view.").classes("text-xs lab-muted")
                if not flexibility:
                    ui.label("No room flexibility data for this view.").classes("text-xs lab-muted")
                for ident, value in sorted(flexibility.items(), key=lambda pair: -pair[1].get("score", 0)):
                    ui.label(f"{names.get(ident, ident)} · {value.get('score', 0)*100:.0f}/100").classes("text-sm font-medium")
                    reason = value.get("reason")
                    ui.label(reason or f"Area {value.get('area', 0):.1f} u² · Headroom {value.get('area_headroom', 0):.1f} u²").classes("text-xs lab-muted")
            else:
                if mode == "Candidates":
                    ui.label("Top recorded valid alternatives. Later candidates use the intermediate repair geometry.").classes("text-xs lab-muted")
                if not rows:
                    ui.label("No geometry recorded for this view.").classes("text-xs lab-muted")
                for label, detail in rows:
                    ui.label(label).classes("text-sm font-medium")
                    ui.label(detail).classes("text-xs lab-muted")
                if mode == "Candidates":
                    reasons = Counter(e.get("detail", "unknown") for e in diagnostics if e["kind"] == "rejected")
                    for reason, count in reasons.most_common(5):
                        ui.label(f"{reason}: {count}").classes("text-xs lab-muted")
