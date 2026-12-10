"""Dedicated hint-map playback workspace using existing run observations."""

import json
from pathlib import Path

from nicegui import ui

from fpg_lab.ui.components import action_button

from .archive_canvas import ArchiveCanvas, hint_payload
from .config import descriptor_text


class ObservationIndex:
    """Index committed JSONL offsets once instead of rescanning for every replay step."""

    def __init__(self, path):
        self.file = Path(path) / "observations.jsonl"
        self.offsets = []
        self.positions = {}
        self.end = 0

    def sync(self, limit):
        if len(self.offsets) >= limit:
            return
        try:
            with self.file.open("rb") as stream:
                stream.seek(self.end)
                while len(self.offsets) < limit:
                    offset = stream.tell()
                    line = stream.readline()
                    if not line or not line.endswith(b"\n"):
                        break
                    if line.strip():
                        record = json.loads(line)
                        evaluation_id = record["evaluation_id"]
                        self.offsets.append(offset)
                        self.positions[evaluation_id] = len(self.offsets)
                    self.end = stream.tell()
        except (OSError, ValueError, KeyError):
            # The previous committed prefix remains readable.
            return

    def read(self, position):
        if not 1 <= position <= len(self.offsets):
            return None
        try:
            with self.file.open("rb") as stream:
                stream.seek(self.offsets[position - 1])
                return json.loads(stream.readline())
        except (OSError, ValueError):
            return None


def _score(value):
    return "—" if value is None else f"{value:.2f}"


def _title(value):
    return str(value or "").replace("_", " ").capitalize()


class HintReplay:
    def __init__(self, path, *, running=False, on_cancel=None):
        self.index = ObservationIndex(path)
        self.data = {}
        self.current = None
        self.record = None
        self.position = 1
        self.playing = False
        self.elapsed = 0.0
        self.syncing = False
        self.record_key = None
        self.preview = False

        # This row spans both columns and contains only the discrete timeline.
        with ui.row().classes("t01a-replay-timeline"):
            self.timeline_label = ui.label("0 / 0").classes("text-xs tabular-nums")
            self.slider = ui.slider(min=1, max=2, value=1, step=1).props("dense").classes(
                "grow min-w-0"
            )
            self.slider.disable()

        with ui.element("div").classes("t01a-hint-layout"):
            with ui.column().classes("t01a-hint-canvas"):
                with ui.row().classes("w-full items-center justify-between gap-2"):
                    ui.label("Candidate hint map").classes("t01a-section")
                    with ui.row().classes("items-center gap-1"):
                        ui.button(icon="remove", on_click=lambda: self.canvas.camera("out")).props(
                            "flat dense"
                        ).tooltip("Zoom out")
                        ui.button(icon="add", on_click=lambda: self.canvas.camera("in")).props(
                            "flat dense"
                        ).tooltip("Zoom in")
                        ui.button("Fit", icon="fit_screen", on_click=lambda: self.canvas.camera("fit")).props(
                            "flat dense no-caps"
                        ).tooltip("Fit hint map")
                self.canvas = ArchiveCanvas("hints")
                ui.label("Wheel: zoom · drag: pan · raw: hollow · refined: filled · removed: dashed amber").classes(
                    "t01a-note"
                )
            with ui.column().classes("t01a-hint-sidebar"):
                self.heading = ui.label("Waiting for recorded evaluations").classes("t01a-section")
                self.record_status = ui.label().classes("t01a-note")
                with ui.row().classes("w-full items-center justify-between gap-1"):
                    self.first = ui.button(icon="first_page", on_click=lambda: self.seek(1)).props("flat dense")
                    self.first.tooltip("First evaluation")
                    self.previous = ui.button(icon="skip_previous", on_click=lambda: self.seek(self.position if self.preview else self.position - 1)).props("flat dense")
                    self.previous.tooltip("Previous evaluation")
                    self.play = action_button("Play", icon="play_arrow", on_click=self.toggle_play).props("dense no-caps")
                    self.next = ui.button(icon="skip_next", on_click=lambda: self.seek(self.position + 1)).props("flat dense")
                    self.next.tooltip("Next evaluation")
                    self.last = ui.button(icon="last_page", on_click=lambda: self.seek(len(self.index.offsets))).props("flat dense")
                    self.last.tooltip("Latest committed evaluation")
                with ui.row().classes("w-full items-center justify-between gap-2"):
                    self.follow = ui.checkbox("Follow latest", value=running).props("dense")
                    self.speed = ui.select({.5: "0.5×", 1: "1×", 2: "2×", 4: "4×"}, value=1, label="Speed").props(
                        "outlined dense"
                    ).classes("w-24")
                self.best = action_button("Jump to best candidate", role="general", icon="star", on_click=self.jump_best).props(
                    "outline dense no-caps"
                ).classes("w-full")
                self.best.tooltip("Best usable candidate, or the closest rejected candidate when the archive is empty")
                self.cancel = action_button("Cancel run", role="danger", on_click=on_cancel).props(
                    "outline dense no-caps"
                ).classes("w-full")
                ui.separator()
                ui.label("Visible layers").classes("font-semibold text-sm")
                with ui.grid(columns=2).classes("w-full gap-x-2 gap-y-0"):
                    self.raw = ui.checkbox("Raw hints", value=False).props("dense")
                    self.refined = ui.checkbox("Refined hints", value=True).props("dense")
                    self.routes = ui.checkbox("Final routes", value=False).props("dense").tooltip("Show routes recorded after circulation refinement.")
                    self.removed = ui.checkbox("Removed hints", value=False).props("dense").tooltip("Highlight raw hints removed by refinement.")
                    self.grid = ui.checkbox("Grid", value=True).props("dense")
                    self.labels = ui.checkbox("Room labels", value=True).props("dense")
                ui.label("Display only. Routes and scores are recorded refinement results.").classes("t01a-note")
                ui.separator()
                self.scoring = ui.column().classes("w-full gap-2")
                self.export = action_button("Export hint map", icon="download", on_click=self.download).props(
                    "outline dense no-caps"
                ).classes("w-full")

        self.slider.on_value_change(self._slider_changed)
        self.follow.on_value_change(self._follow_changed)
        for option in (self.raw, self.refined, self.routes, self.removed, self.grid, self.labels):
            option.on_value_change(lambda _: self.draw())
        self._controls()

    def _controls(self):
        count = len(self.index.offsets)
        self.syncing = True
        try:
            self.slider.props(f"max={max(2, count)}")
            self.slider.set_value(max(1, min(self.position, count)))
            self.slider.set_enabled(count > 1)
            self.timeline_label.set_text(f"{self.position if count else 0:,} / {count:,}")
            self.first.set_enabled(count > 0 and (self.position > 1 or self.preview))
            self.previous.set_enabled(count > 0 and (self.position > 1 or self.preview))
            self.play.set_enabled(count > 1)
            self.next.set_enabled(count > 0 and self.position < count)
            self.last.set_enabled(count > 0 and (self.position < count or self.preview))
            has_elites = bool(self.data.get("elites"))
            rejected_id = self.data.get("best_rejected_evaluation_id")
            self.best.set_text("Jump to best candidate" if has_elites else "Inspect best rejected candidate")
            self.best.set_enabled(has_elites or rejected_id in self.index.positions)
            self.export.set_enabled(bool(self.record and self.record.get("usable") and not self.preview))
            self.cancel.set_visibility(self.data.get("status") == "running")
        finally:
            self.syncing = False

    def pause(self):
        self.playing = False
        self.elapsed = 0.0
        self.play.set_text("Play")

    def _stop_follow(self):
        self.syncing = True
        try:
            self.follow.set_value(False)
        finally:
            self.syncing = False

    def _slider_changed(self, event):
        if not self.syncing:
            self.seek(int(event.value))

    def _follow_changed(self, event):
        if not self.syncing and event.value:
            self.pause()
            self.refresh(self.data, self.current)
        elif not self.syncing and self.preview:
            self.seek(self.position)

    def seek(self, position, *, manual=True):
        if manual:
            self.pause()
            self._stop_follow()
        count = len(self.index.offsets)
        self.position = max(1, min(int(position), count))
        self._show(self.index.read(self.position), preview=False)
        self._controls()

    def jump(self, evaluation_id):
        position = self.index.positions.get(evaluation_id)
        if position is None:
            ui.notify("Evaluation is not in the committed replay yet", type="warning")
            return
        self.seek(position)

    def jump_best(self):
        elites = self.data.get("elites") or []
        if elites:
            self.jump(max(elites, key=lambda e: e["score"])["evaluation_id"])
        elif self.data.get("best_rejected_evaluation_id") is not None:
            self.jump(self.data["best_rejected_evaluation_id"])

    def toggle_play(self):
        if self.playing:
            self.pause()
            return
        if len(self.index.offsets) < 2:
            return
        self._stop_follow()
        if self.position >= len(self.index.offsets):
            self.seek(1, manual=False)
        else:
            self.seek(self.position, manual=False)
        self.playing = True
        self.play.set_text("Pause")

    def tick(self, seconds=.25):
        if not self.playing:
            return
        self.elapsed += seconds * self.speed.value
        if self.elapsed >= 1:
            self.elapsed -= 1
            if self.position >= len(self.index.offsets):
                self.pause()
            else:
                self.seek(self.position + 1, manual=False)

    def refresh(self, data, current=None):
        self.data, self.current = data, current
        self.index.sync(data.get("evaluated", 0))
        count = len(self.index.offsets)
        if self.follow.value:
            previous_position = self.position
            self.position = max(1, count)
            # Only the newest uncommitted evaluation is available as a live preview.
            row = (current or {}).get("record")
            if data.get("status") == "running" and row and row["evaluation_id"] not in self.index.positions:
                self._show(row, preview=True)
            elif self.record is None or self.preview or previous_position != self.position:
                self._show(self.index.read(self.position), preview=False)
        elif self.record is None and count:
            self._show(self.index.read(self.position), preview=False)
        elif self.record is None:
            self._show(None, preview=False)
        self._controls()

    def _show(self, record, *, preview):
        key = (record.get("evaluation_id") if record else None, preview)
        if self.record_key == key:
            return
        self.record_key, self.record, self.preview = key, record, preview
        self.draw()
        self.render_score()

    def draw(self):
        self.canvas.send(hint_payload(
            self.record, raw=self.raw.value, refined=self.refined.value,
            routes=self.routes.value, grid=self.grid.value, labels=self.labels.value,
            removed=self.removed.value,
        ))

    def render_score(self):
        row = self.record
        self.scoring.clear()
        if not row:
            self.heading.set_text("Waiting for recorded evaluations")
            self.record_status.set_text("")
            return
        outcome = row.get("outcome") or row.get("archive_event")
        self.heading.set_text(f"Evaluation #{row['evaluation_id']}")
        self.record_status.set_text("Live preview · awaiting archive commit" if self.preview else _title(outcome or "Recorded"))
        scoring = row.get("scoring") or {}
        with self.scoring:
            ui.label("Functional score" if "functional_score" in scoring else "Candidate score").classes("t01a-note")
            ui.label(f"{_score(row.get('score'))} / 100").classes("text-2xl font-semibold tabular-nums")
            if "critical_score" in scoring:
                ui.label(f"Critical score: {_score(scoring['critical_score'])} / 100").classes("font-semibold tabular-nums")
            critical = scoring.get("passed_critical_checks")
            if critical is not None:
                ui.label("Critical checks passed" if critical else "Critical checks failed").classes(
                    "text-sm text-green-300" if critical else "text-sm text-red-300"
                )
            ui.label(
                f"Hallways: {row.get('raw_hallway_count', '—')} → "
                f"{row.get('retained_hallway_count') if row.get('retained_hallway_count') is not None else '—'}"
            ).classes("text-sm lab-muted")
            origin = _title(row.get("source")) or "Source not recorded"
            if row.get("parent_evaluation_id") is not None:
                origin += f" · Parent #{row['parent_evaluation_id']}"
                if row.get("parent_score_type") == "critical":
                    origin += " (critical-score mutation)"
            if row.get("batch_id") is not None:
                origin += f" · Batch {row['batch_id']}"
            ui.label(origin).classes("t01a-note")
            if row.get("error"):
                error = row["error"]
                ui.label(f"{_title(error.get('stage'))}: {error.get('message', 'Evaluation error')}").classes(
                    "text-xs text-orange-300"
                )
            ui.separator()
            measures = row.get("measures")
            if measures:
                ui.label("Diversity descriptors").classes("font-semibold text-sm")
                for label, value in descriptor_text(measures):
                    with ui.row().classes("w-full items-center justify-between gap-2"):
                        ui.label(label).classes("text-sm grow")
                        ui.label(value).classes("font-semibold tabular-nums")
                ui.separator()
            ui.label("Evaluator breakdown").classes("font-semibold text-sm")
            evaluators = scoring.get("evaluator_results") or []
            if not evaluators:
                ui.label("No evaluator scores recorded").classes("t01a-note")
            for item in evaluators:
                with ui.row().classes("w-full items-center justify-between gap-2"):
                    label = _title(item.get("evaluator_key"))
                    if item.get("category") == "critical":
                        label += " · Critical"
                    ui.label(label).classes("text-sm grow")
                    ui.label(_score(item.get("raw_score"))).classes("font-semibold tabular-nums")
                parts = []
                if item.get("normalized_weight") is not None:
                    parts.append(f"Weight {item['normalized_weight']:.1%}")
                if item.get("contribution") is not None:
                    parts.append(f"Contribution {_score(item['contribution'])}")
                if item.get("status"):
                    parts.append(_title(item["status"]))
                if item.get("passed_threshold") is not None:
                    parts.append("Passed" if item["passed_threshold"] else "Failed")
                if parts:
                    ui.label(" · ".join(parts)).classes("t01a-note")
                for finding in item.get("findings") or []:
                    if finding.get("code") == "CLEARANCE_RULE_RESULT":
                        ui.label(finding["message"]).classes("t01a-note")
            if row.get("timings"):
                with ui.expansion("Stage timings").classes("w-full"):
                    for key, value in row["timings"].items():
                        with ui.row().classes("w-full justify-between items-center"):
                            ui.label(_title(key)).classes("t01a-note")
                            ui.label(f"{value:.3f} s").classes("text-xs tabular-nums")

    def download(self):
        if not self.record or not self.record.get("usable") or self.preview:
            return
        try:
            from .export import export

            elite = {"evaluation_id": self.record["evaluation_id"], "record": self.record}
            doc = export(self.data, elite)
            ui.download(json.dumps(doc, indent=2).encode(), f"t01a-{elite['evaluation_id']}.json")
        except Exception as exc:
            ui.notify(str(exc), type="negative")
