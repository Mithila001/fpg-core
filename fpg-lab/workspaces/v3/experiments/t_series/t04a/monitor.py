"""Read-only live monitor and replay view for recorded MCP experiments."""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

from infrastructure.experiment_history import ExperimentHistory, quality_progression
from infrastructure.visualization import FloorPlanCanvas
from nicegui import ui

from fpg_lab.ui.components import shell

from .__main__ import ROOT


async def monitor_view() -> None:
    shell("T-04-A · AI Experiments", back_link="/experiments/t04a")
    ui.dark_mode().enable()
    overview = ui.label("Loading AI experiment history…").classes("text-sm")
    await ui.context.client.connected()
    root = PathFromEnv()
    history = ExperimentHistory(root)
    selector = ui.select([], value=None, label="Experiment").classes("w-full")
    row = ui.row().classes("w-full items-start gap-3 flex-wrap")
    selected = {"sequence": None, "follow": True, "signature": None, "shown": None, "chart": None}

    with row:
        with ui.column().classes("grow min-w-0").style("flex: 3 1 650px"):
            controls = ui.row().classes("items-center gap-2")
            canvas = FloorPlanCanvas()
            with controls:
                previous = ui.button("Previous")
                position = ui.label("No candidate")
                following = ui.button("Next")
                latest = ui.button("Latest")
                best_button = ui.button("Best")
                follow = ui.checkbox("Follow latest", value=True)
                ui.button("Zoom in", on_click=lambda: canvas.camera("in")).props("flat dense")
                ui.button("Zoom out", on_click=lambda: canvas.camera("out")).props("flat dense")
                ui.button("Fit", on_click=lambda: canvas.camera("fit")).props("flat dense")
            chart = ui.echart({
                "tooltip": {"trigger": "axis"},
                "xAxis": {"type": "category", "name": "Evaluation"},
                "yAxis": {"type": "value", "min": 0, "max": 100, "name": "Official quality"},
                "series": [],
            }).classes("w-full h-48")
            feedback = ui.expansion("Evaluation feedback", icon="fact_check").classes("w-full")
            with feedback:
                feedback_text = ui.column().classes("w-full gap-2")
                raw_feedback = ui.expansion("Raw response data")
                with raw_feedback:
                    raw_feedback_text = ui.label().classes("text-xs whitespace-pre-wrap")
                evidence = ui.expansion("Detailed recorded evidence")
                with evidence:
                    evidence_text = ui.label().classes("text-xs whitespace-pre-wrap")
        with ui.column().classes("min-w-72 max-w-full").style("flex: 1 1 280px"):
            ui.label("Candidate history").classes("font-semibold")
            candidate_list = ui.column().classes("w-full gap-1")
            ui.label("Recent activity").classes("font-semibold mt-4")
            activity_list = ui.column().classes("w-full gap-1")

    current = {"evaluations": [], "record": None, "elapsed_anchor": None, "elapsed_at": None}

    def select_sequence(sequence: int | None, *, user_action: bool = False) -> None:
        if user_action:
            selected["follow"] = False
            follow.value = False
        selected["sequence"] = sequence
        items = current["evaluations"]
        item = next((entry for entry in items if entry.get("evaluation_sequence") == sequence), None)
        record = current["record"] or {}
        requirements = history.requirements(selector.value, record=record)
        candidate = history.candidate(selector.value, item, record=record) if item else None
        # The geometry itself, rather than the sequence, determines whether to redraw.
        message = "Candidate geometry is unavailable for this submission." if item and candidate is None else "Select an evaluation"
        display_key = (selector.value, candidate, requirements, message)
        if selected["shown"] != display_key:
            canvas.show(candidate, requirements if candidate else None, message,
                        preserve_camera=selected["shown"] is not None)
            selected["shown"] = display_key
        position.set_text(f"Evaluation {sequence} / {len(items)}" if item else "No candidate selected")
        if item:
            response = item.get("response") if isinstance(item.get("response"), dict) else {}
            response_data = response.get("data") if isinstance(response.get("data"), dict) else {}
            payload = response_data
            raw_feedback_text.set_text(json.dumps({
                "outcome": item.get("outcome"), "validity": item.get("validity"),
                "execution_status": response_data.get("execution_status"),
                "official_quality_score": item.get("quality_score") if item.get("quality_score_available") else None,
                "response": item.get("response"), "error": item.get("error") or item.get("parse_error"),
            }, ensure_ascii=False, indent=2))
            feedback_text.clear()
            with feedback_text:
                validity = payload.get("validity", item.get("validity", "unavailable"))
                outcome = item.get("outcome", "unavailable")
                quality = payload.get("quality") if isinstance(payload.get("quality"), dict) else {}
                score = item.get("quality_score") if item.get("quality_score_available") else None
                ui.label(f"Validity: {validity} · Execution: {payload.get('execution_status', outcome)}")
                ui.label(f"Official quality score: {score if score is not None else 'Unavailable'}")
                coverage = quality.get("coverage") if isinstance(quality.get("coverage"), dict) else {}
                if coverage:
                    ui.label(f"Quality coverage: {coverage.get('weighted', 'Unavailable')}")
                mandatory = payload.get("mandatory") if isinstance(payload.get("mandatory"), dict) else {}
                violations = mandatory.get("violations", [])
                blocked = mandatory.get("blocked_or_undetermined", [])
                for title, rows in (("Failed mandatory rules", violations), ("Blocked or undetermined checks", blocked)):
                    with ui.expansion(f"{title} ({len(rows) if isinstance(rows, list) else 0})"):
                        for rule in rows if isinstance(rows, list) else []:
                            if not isinstance(rule, dict):
                                continue
                            ui.label(f"{rule.get('rule_id', 'Rule')} · {rule.get('status', 'unavailable')}").classes("font-medium")
                            for finding in rule.get("findings", []) if isinstance(rule.get("findings"), list) else []:
                                if isinstance(finding, dict):
                                    measurement = finding.get("actual")
                                    expected = finding.get("expected")
                                    ui.label(f"{finding.get('message', finding.get('code', 'Finding'))}"
                                             + (f" · actual {measurement}" if measurement is not None else "")
                                             + (f" · expected {expected}" if expected is not None else "")).classes("text-sm")
                                    subjects = finding.get("subjects")
                                    if subjects:
                                        ui.label(f"Affected: {', '.join(map(str, subjects))}").classes("text-xs lab-muted")
                deficiencies = payload.get("quality_deficiencies", [])
                with ui.expansion(f"Significant quality deficiencies ({len(deficiencies) if isinstance(deficiencies, list) else 0})"):
                    for finding in deficiencies if isinstance(deficiencies, list) else []:
                        if isinstance(finding, dict):
                            ui.label(f"{finding.get('rule_id', finding.get('code', 'Quality'))} · {finding.get('message', finding.get('status', ''))}").classes("text-sm")
                error = item.get("error") or item.get("parse_error")
                if error:
                    ui.label(f"Error: {error}").classes("text-sm text-warning")
            detail = history.evidence(selector.value, item)
            evidence_text.set_text(json.dumps(detail, ensure_ascii=False, indent=2) if detail else
                                   "Detailed evidence is unavailable in this record.")
        else:
            feedback_text.clear()
            with feedback_text:
                ui.label("No evaluation selected.")
            raw_feedback_text.set_text("")
            evidence_text.set_text("No detailed evidence available.")
        if user_action:
            selected["signature"] = None
            refresh()

    def move(offset: int) -> None:
        items = current["evaluations"]
        if not items:
            return
        indexes = [item.get("evaluation_sequence") for item in items]
        try:
            index = indexes.index(selected["sequence"])
        except ValueError:
            index = len(indexes) - 1
        index = max(0, min(len(indexes) - 1, index + offset))
        select_sequence(indexes[index], user_action=True)

    previous.on_click(lambda: move(-1))
    following.on_click(lambda: move(1))
    latest.on_click(lambda: select_sequence(current["evaluations"][-1].get("evaluation_sequence") if current["evaluations"] else None, user_action=True))

    def select_best() -> None:
        record = current["record"] or {}
        best = record.get("best_candidate") or {}
        select_sequence(best.get("evaluation_sequence"), user_action=True)

    best_button.on_click(select_best)
    follow.on_value_change(lambda event: selected.update(follow=bool(event.value)))

    def refresh() -> None:
        records = history.list_experiments()
        ids = [item["experiment_id"] for item in records]
        if selector.options != ids:
            selector.set_options(ids)
        if not selector.value and ids:
            selector.value = ids[0]
        if not selector.value:
            overview.set_text("Waiting for an AI experiment to be recorded.")
            return
        record = next((entry for entry in records if entry["experiment_id"] == selector.value), None)
        if record is None:
            overview.set_text("Record is unavailable or unreadable; retrying.")
            return
        if (record == current["record"] and record.get("status") in
                ("completed", "interrupted", "failed", "budget_exhausted") and selected["signature"] is not None):
            return
        if record != current["record"]:
            current["elapsed_anchor"] = record.get("elapsed_seconds")
            current["elapsed_at"] = time.monotonic()
        current["record"] = record
        items = history.evaluations(selector.value, record=record)
        current["evaluations"] = items
        status = record.get("status_summary") or {}
        best = record.get("best_candidate") or {}
        score = best.get("quality_score")
        valid_count = status.get("valid_candidate_count", record.get("valid_candidate_count", 0))
        valid_no_score = status.get("valid_candidates_without_score", record.get("valid_candidates_without_score", 0))
        score_state = ("no valid design" if not valid_count else
                       "valid design; official score unavailable" if score is None else "official score available")
        target = status.get("target_quality_score", (record.get("execution_configuration") or {}).get("target_quality_score"))
        if isinstance(target, bool) or not isinstance(target, (int, float)) or not math.isfinite(target) or not 0 <= target <= 100:
            target = None
        reason = record.get("termination_reason")
        recorded_status = record.get("status", "unknown")
        elapsed = record.get("elapsed_seconds")
        elapsed_label = f"{elapsed:.1f}s" if isinstance(elapsed, (int, float)) else "unavailable"
        if recorded_status == "active" and isinstance(current["elapsed_anchor"], (int, float)):
            elapsed_label = f"~{current['elapsed_anchor'] + max(0, time.monotonic() - current['elapsed_at']):.1f}s estimate (recorded {elapsed_label})"
        execution_config = record.get("execution_configuration") or {}
        time_budget = execution_config.get("max_duration_seconds", "—")
        evaluation_budget = execution_config.get("max_evaluations", "—")
        shown_status = "active · process unconfirmed" if recorded_status == "active" else recorded_status
        limitations = record.get("reader_limitations", [])
        if not history.requirements(selector.value, record=record) and not limitations:
            limitations = ["Trusted requirements snapshot unavailable or malformed."]
        overview.set_text(
            f"{record.get('experiment_id')} · {shown_status} · "
            f"elapsed {elapsed_label} · "
            f"budget {time_budget}s · "
            f"evaluations {len(items)}/{evaluation_budget} · "
            f"valid {valid_count} ({valid_no_score} without official score; {score_state}) · "
            f"best {score if score is not None else 'Unavailable'} · target {target if target is not None else 'Unavailable'} · "
            f"achieved {'yes' if record.get('target_achieved') else 'no'}" +
            (f" · termination {reason}" if reason else "") +
            (" · " + "; ".join(limitations) if limitations else "")
        )
        if selected["follow"] and items:
            selected["sequence"] = items[-1].get("evaluation_sequence")
        elif selected["sequence"] is not None and not any(i.get("evaluation_sequence") == selected["sequence"] for i in items):
            selected["sequence"] = None
        select_sequence(selected["sequence"])
        sequences = [item.get("evaluation_sequence") for item in items]
        index = sequences.index(selected["sequence"]) if selected["sequence"] in sequences else -1
        previous.set_enabled(index > 0)
        following.set_enabled(0 <= index < len(items) - 1)
        latest.set_enabled(bool(items) and index != len(items) - 1)
        best_sequence = best.get("evaluation_sequence")
        best_button.set_enabled(best_sequence in sequences and score is not None)
        signature = (selected["sequence"], best_sequence, json.dumps(items, sort_keys=True, default=str))
        if signature != selected["signature"]:
            candidate_list.clear()
            with candidate_list:
                best_sequence = (record.get("best_candidate") or {}).get("evaluation_sequence")
                for item in items:
                    seq = item.get("evaluation_sequence")
                    outcome = item.get("outcome", "unknown")
                    valid = item.get("validity") or outcome
                    q = item.get("quality_score") if item.get("quality_score_available") else None
                    mark = " · BEST" if seq == best_sequence else ""
                    duration = item.get("duration_seconds")
                    duration_label = f"{duration:.2f}s" if isinstance(duration, (int, float)) else "time unavailable"
                    title = f"#{seq} · {valid}{mark} · {q if q is not None else 'no score'} · {duration_label}"
                    color = "text-positive" if valid == "valid" else "text-negative" if valid == "invalid" else "text-warning"
                    ui.button(title, on_click=lambda seq=seq: select_sequence(seq, user_action=True)).props("flat dense").classes(f"w-full justify-start {color}" + (" bg-blue-10" if seq == selected["sequence"] else ""))
            selected["signature"] = signature
        data = quality_progression(items)
        chart_signature = (tuple(data["sequence"]), tuple(data["score"]), tuple(data["best"]), target)
        if chart_signature != selected["chart"]:
            chart.options["xAxis"]["data"] = [str(v) for v in data["sequence"]]
            chart.options["series"] = [
                {"name": "Official score", "type": "line", "connectNulls": False, "data": data["score"]},
                {"name": "Best so far", "type": "line", "connectNulls": True, "data": data["best"]},
                {"name": "Target", "type": "line", "symbol": "none", "lineStyle": {"type": "dashed"},
                 "data": [target] * len(items) if target is not None else [None] * len(items)},
            ]
            chart.update()
            selected["chart"] = chart_signature
        activity_list.clear()
        with activity_list:
            for event in history.activity(selector.value, 8):
                capability = event.get("capability") or event.get("capability_name") or "Event"
                outcome = event.get("operation_status") or event.get("outcome") or event.get("status") or "recorded"
                duration = event.get("duration_ms")
                duration_text = f" · {duration / 1000:.2f}s" if isinstance(duration, (int, float)) else ""
                detail = event.get("error") or event.get("detail") or event.get("event") or ""
                ui.label(f"{event.get('timestamp', '')} · {capability} · {outcome}{duration_text} · {detail}").classes("text-xs lab-muted")
    def switch_experiment(_event=None) -> None:
        selected.update(sequence=None, follow=True, signature=None, shown=None, chart=None)
        current["record"] = None
        follow.value = True
        refresh()

    selector.on_value_change(switch_experiment)
    timer = ui.timer(1.0, refresh)
    refresh()


def PathFromEnv() -> Path:
    configured = os.environ.get("FPG_V3_MCP_RECORDING_ROOT")
    return Path(configured) if configured else ROOT.parents[4] / "data" / "v3" / "mcp-experiments"
