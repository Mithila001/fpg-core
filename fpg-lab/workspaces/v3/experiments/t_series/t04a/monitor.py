"""Read-only live monitor and replay view for recorded MCP experiments."""

from __future__ import annotations

import json
import os
from pathlib import Path

from infrastructure.experiment_history import ExperimentHistory, quality_progression
from infrastructure.visualization import FloorPlanCanvas
from nicegui import ui

from fpg_lab.ui.components import shell

from .__main__ import ROOT


async def monitor_view() -> None:
    await ui.context.client.connected()
    ui.dark_mode().enable()
    shell("T-04-A · AI Experiments", back_link="/experiments/t04a")
    root = PathFromEnv()
    history = ExperimentHistory(root)
    records = history.list_experiments()
    ids = [item.get("experiment_id", "") for item in records if item.get("experiment_id")]
    if not ids:
        ui.label("No recorded AI experiments yet.").classes("lab-muted")
        ui.link("Back to Floor Plan Input", "/experiments/t04a")
        return

    selector = ui.select(ids, value=ids[0], label="Experiment").classes("w-full")
    overview = ui.label().classes("text-sm")
    row = ui.row().classes("w-full items-start gap-3 flex-wrap")
    selected = {"sequence": None, "follow": True, "signature": None, "shown": None}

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
            chart = ui.echart({
                "tooltip": {"trigger": "axis"},
                "xAxis": {"type": "category", "name": "Evaluation"},
                "yAxis": {"type": "value", "min": 0, "max": 100, "name": "Official quality"},
                "series": [],
            }).classes("w-full h-48")
            feedback = ui.expansion("Evaluation feedback", icon="fact_check").classes("w-full")
            with feedback:
                feedback_text = ui.label().classes("text-xs whitespace-pre-wrap")
                evidence = ui.expansion("Detailed recorded evidence")
                with evidence:
                    evidence_text = ui.label().classes("text-xs whitespace-pre-wrap")
        with ui.column().classes("min-w-72 max-w-full").style("flex: 1 1 280px"):
            ui.label("Candidate history").classes("font-semibold")
            candidate_list = ui.column().classes("w-full gap-1")
            ui.label("Recent activity").classes("font-semibold mt-4")
            activity_list = ui.column().classes("w-full gap-1")

    current = {"evaluations": []}

    def select_sequence(sequence: int | None, *, user_action: bool = False) -> None:
        if user_action:
            selected["follow"] = False
            follow.value = False
        selected["sequence"] = sequence
        items = history.evaluations(selector.value)
        item = next((entry for entry in items if entry.get("evaluation_sequence") == sequence), None)
        display_key = (selector.value, sequence)
        if selected["shown"] != display_key:
            requirements = history.requirements(selector.value)
            candidate = history.candidate(selector.value, item) if item else None
            message = "This submission has no recorded candidate geometry." if item and candidate is None else "Select an evaluation"
            canvas.show(candidate, requirements, message, preserve_camera=selected["shown"] is not None)
            selected["shown"] = display_key
        position.set_text(f"Evaluation {sequence} / {len(items)}" if item else "No candidate selected")
        if item:
            response = item.get("response") if isinstance(item.get("response"), dict) else {}
            response_data = response.get("data") if isinstance(response.get("data"), dict) else {}
            feedback_text.set_text(json.dumps({
                "outcome": item.get("outcome"), "validity": item.get("validity"),
                "execution_status": response_data.get("execution_status"),
                "official_quality_score": item.get("quality_score") if item.get("quality_score_available") else None,
                "response": item.get("response"), "error": item.get("error") or item.get("parse_error"),
            }, ensure_ascii=False, indent=2))
            detail = history.evidence(selector.value, item)
            evidence_text.set_text(json.dumps(detail, ensure_ascii=False, indent=2) if detail else
                                   "Detailed evidence is unavailable in this record.")
        else:
            feedback_text.set_text("No evaluation selected.")
            evidence_text.set_text("No detailed evidence available.")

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
        record = history.load(selector.value) or {}
        best = record.get("best_candidate") or {}
        select_sequence(best.get("evaluation_sequence"), user_action=True)

    best_button.on_click(select_best)
    follow.on_value_change(lambda event: selected.update(follow=bool(event.value)))

    def refresh() -> None:
        record = history.load(selector.value)
        if record is None:
            overview.set_text("Record is unavailable or unreadable; retrying.")
            return
        items = history.evaluations(selector.value)
        current["evaluations"] = items
        status = record.get("status_summary") or {}
        best = record.get("best_candidate") or {}
        score = best.get("quality_score")
        valid_count = status.get("valid_candidate_count", record.get("valid_candidate_count", 0))
        valid_no_score = status.get("valid_candidates_without_score", record.get("valid_candidates_without_score", 0))
        score_state = ("no valid design" if not valid_count else
                       "valid design; official score unavailable" if score is None else "official score available")
        target = status.get("target_quality_score", (record.get("execution_configuration") or {}).get("target_quality_score"))
        reason = record.get("termination_reason")
        recorded_status = record.get("status", "unknown")
        elapsed = record.get("elapsed_seconds")
        elapsed_label = f"{elapsed:.1f}s" if isinstance(elapsed, (int, float)) else "unavailable"
        execution_config = record.get("execution_configuration") or {}
        time_budget = execution_config.get("max_duration_seconds", "—")
        evaluation_budget = execution_config.get("max_evaluations", "—")
        shown_status = "active · process unconfirmed" if recorded_status == "active" else recorded_status
        limitations = record.get("reader_limitations", [])
        if not history.requirements(selector.value) and not limitations:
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
        signature = (len(items), tuple((i.get("outcome"), i.get("quality_score"), i.get("candidate_geometry_ref")) for i in items))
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
                    ui.button(title, on_click=lambda seq=seq: select_sequence(seq, user_action=True)).props("flat dense").classes(f"w-full justify-start {color}")
            selected["signature"] = signature
        data = quality_progression(items)
        chart.options["xAxis"]["data"] = [str(v) for v in data["sequence"]]
        chart.options["series"] = [
            {"name": "Official score", "type": "line", "connectNulls": False, "data": data["score"]},
            {"name": "Best so far", "type": "line", "connectNulls": True, "data": data["best"]},
        ]
        chart.update()
        activity_list.clear()
        with activity_list:
            for event in history.activity(selector.value, 8):
                ui.label(f"{event.get('timestamp', '')} · {event.get('event', '')} · {event.get('operation_status', '')}").classes("text-xs lab-muted")
        if selected["follow"] and items:
            select_sequence(items[-1].get("evaluation_sequence"))
        elif selected["sequence"] is not None and not any(i.get("evaluation_sequence") == selected["sequence"] for i in items):
            select_sequence(None)
        if record.get("status") in {"completed", "interrupted", "failed", "budget_exhausted"}:
            timer.deactivate()

    def switch_experiment(_event=None) -> None:
        selected.update(sequence=None, follow=True, signature=None, shown=None)
        follow.value = True
        refresh()

    selector.on_value_change(switch_experiment)
    timer = ui.timer(1.0, refresh)
    refresh()


def PathFromEnv() -> Path:
    configured = os.environ.get("FPG_V3_MCP_RECORDING_ROOT")
    return Path(configured) if configured else ROOT.parents[4] / "data" / "v3" / "mcp-experiments"
