"""T01A setup and saved run workspace."""

from __future__ import annotations

import importlib.util
import json
import re
from collections import deque
from copy import deepcopy
from itertools import islice

import plotly.graph_objects as go
from nicegui import ui

from fpg_lab.database.serialization import row_document
from fpg_lab.services.common import FloorPlanTemplateService, SystemConfigurationService
from fpg_lab.ui.components import action_button, db_call, shell
from fpg_lab.ui.result_layout import ResultWorkspace
from fpg_lab.visualization.figures import candidate_map, figure, floor_plan

from . import storage
from .config import Settings


async def setup_page(runtime):
    shell("T-01-A · Quality-Diversity Candidate Search", back_link="/")
    available = importlib.util.find_spec("ribs") is not None
    if not available:
        ui.label(
            "Install the trial dependencies: python -m pip install -r fpg_lab/t_series/t01a/requirements.txt"
        ).classes("text-orange-300")
    try:
        profiles, templates = await db_call(
            runtime,
            lambda session: (
                [
                    row_document(r)
                    for r in SystemConfigurationService(session, runtime.codec).list(
                        limit=500, offset=0
                    )[0]
                ],
                [
                    row_document(r)
                    for r in FloorPlanTemplateService(session).list(limit=500, offset=0)[0]
                ],
            ),
        )
    except Exception as exc:
        ui.label(str(exc)).classes("text-red-300")
        return
    with ui.row().classes("w-full items-start"):
        with ui.column().classes("grow min-w-96"):
            profile = ui.select(
                {r["id"]: r["name"] for r in profiles},
                value=next((r["id"] for r in profiles if r["is_active"]), None),
                label="Profile",
            ).classes("w-full")
            default = next(
                (r for r in templates if r["name"] == "Full Template (Default)"),
                templates[0] if templates else None,
            )
            request = ui.textarea(
                "Request JSON",
                value=json.dumps(default["template_data"], indent=2) if default else "{}",
            )
            request.classes("w-full").props(
                'outlined input-style="font-family: monospace; min-height: 400px"'
            )

            def select_template(event):
                selected = next((r for r in templates if r["id"] == event.value), None)
                if selected:
                    request.set_value(json.dumps(selected["template_data"], indent=2))

            template = ui.select(
                {r["id"]: r["name"] for r in templates},
                value=default["id"] if default else None,
                label="Template",
                on_change=select_template,
            ).classes("w-full")
        with ui.column().classes("w-80"):
            engine = ui.select(
                {"map_elites": "MAP-Elites", "optuna": "Optuna baseline"},
                value="map_elites",
                label="Engine",
            ).classes("w-full")
            evaluations = ui.number("Candidate evaluations", value=1000, min=1, precision=0)
            seconds = ui.number("Search seconds", value=60, min=0.1)
            seed = ui.number("Seed", value=42, min=0, precision=0)
            with ui.expansion("Advanced settings").classes("w-full"):
                batch = ui.number("Batch size", value=16, min=1, precision=0)
                hbins = ui.number("Horizontal bins", value=3, min=1, precision=0)
                vbins = ui.number("Vertical bins", value=3, min=1, precision=0)
                csigma = ui.number("Coordinate sigma", value=1.5, min=0.001)
                hsigma = ui.number("Hallway sigma", value=1, min=0.001)
                elites = ui.number("Elite count", value=5, min=1, precision=0)
                attempts = ui.number("Solver attempts", value=0, min=0, precision=0)
                solver_seconds = ui.number("Solver total seconds", value=60, min=0.1)
                diagnostics = ui.checkbox("Detailed diagnostics")
            message = ui.label().classes("text-red-300")

            async def start():
                try:
                    from .worker import start as start_worker

                    selected_profile = next(r for r in profiles if r["id"] == profile.value)
                    selected_template = next(
                        (r for r in templates if r["id"] == template.value), None
                    )
                    settings = Settings(
                        engine=engine.value,
                        evaluations=int(evaluations.value),
                        seconds=float(seconds.value),
                        batch_size=int(batch.value),
                        seed=int(seed.value),
                        horizontal_bins=int(hbins.value),
                        vertical_bins=int(vbins.value),
                        coordinate_sigma=float(csigma.value),
                        hallway_sigma=float(hsigma.value),
                        elite_count=int(elites.value),
                        solver_attempts=int(attempts.value),
                        solver_seconds=float(solver_seconds.value),
                        diagnostics=bool(diagnostics.value),
                    )
                    payload = json.loads(request.value)
                    runtime.codec.validate_payload(selected_profile["configuration_data"])
                    from fpg_lab.inputs import FloorPlanRequest

                    FloorPlanRequest.model_validate(payload)
                    provenance = {
                        "profile_id": selected_profile["id"],
                        "profile_hash": selected_profile["config_hash"],
                        "template_id": template.value,
                        "template_name": selected_template["name"] if selected_template else None,
                    }
                    path = start_worker(
                        payload,
                        deepcopy(selected_profile["configuration_data"]),
                        settings,
                        provenance,
                    )
                    ui.navigate.to(f"/experiments/t01a/runs/{path.name}")
                except Exception as exc:
                    message.set_text(str(exc))

            button = action_button("Run", role="main", on_click=start)
            if not available or not profiles or not templates:
                button.disable()
            ui.label("Archive capacity is determined after preprocessing.").classes("lab-muted")
            ui.label("Recent runs").classes("font-semibold")
            if storage.ROOT.exists():
                for folder in sorted(
                    storage.ROOT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True
                )[:20]:
                    if (folder / "manifest.json").exists():
                        try:
                            info = storage.recover(folder)
                            ui.link(
                                f"{folder.name[:8]} · {info['status']}",
                                f"/experiments/t01a/runs/{folder.name}",
                            )
                        except (OSError, ValueError, KeyError):
                            pass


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
    ui.add_css("""
        @keyframes t01a-pulse { 0%, 100% { opacity: 1; } 50% { opacity: .25; } }
        .t01a-pulse .scatterlayer .trace:last-child { animation: t01a-pulse .45s ease-in-out 2; }
        @media (prefers-reduced-motion: reduce) { .t01a-pulse .scatterlayer .trace:last-child { animation: none; } }
    """)
    workspace = ResultWorkspace(
        f"T01A · {run_id[:8]}",
        back_link="/experiments/t01a",
        views=("Live", "Archive", "Replay", "Compare", "Statistics"),
        default="Live" if manifest["status"] in ("running", "solving") else "Archive",
    )
    state = {
        "manifest": manifest,
        "selected": manifest["elites"][0]["cell"] if manifest.get("elites") else None,
        "replay": 0,
        "playing": False,
        "last_count": -1,
        "latest_current": -1,
        "replay_max": 1,
    }
    with workspace.controls:
        status = ui.label()
        stats = ui.label().classes("whitespace-pre-line")

        def cancel():
            from .worker import cancel as cancel_worker

            if cancel_worker(path):
                ui.notify("Cancellation requested; the current Core call may finish first")
            else:
                ui.notify("This run is no longer active")

        action_button("Cancel run", role="danger", on_click=cancel)
    with workspace.context("Archive"):
        selected_context = ui.label("Select an archive cell").classes("whitespace-pre-line")
    with workspace.main("Live"):
        live_mode = ui.toggle(["Refined", "Raw"], value="Refined")
        live_routes = ui.checkbox("Show routes")
        live_info = ui.label()
        live_plot = ui.plotly(candidate_map(None)).classes("w-full grow")
        live_history = (
            ui.plotly(figure("Quality and coverage"))
            .classes("w-full")
            .style("height: 200px; min-height: 200px")
        )
    with workspace.main("Archive"):
        hallway = ui.select(
            {i: str(i) for i in range((manifest.get("dimensions") or [1, 1, 1])[2])},
            value=manifest["elites"][0]["cell"][2] if manifest.get("elites") else 0,
            label="Retained hallways",
        )
        archive_plot = (
            ui.plotly(figure("Archive")).classes("w-full").style("height: 360px; min-height: 360px")
        )
        cell_select = ui.select({}, label="Inspect elite").classes("w-full")
        archive_map = (
            ui.plotly(candidate_map(None))
            .classes("w-full")
            .style("height: 400px; min-height: 400px")
        )
        archive_info = ui.label().classes("whitespace-pre-line")
        archive_mode = ui.toggle(["Refined", "Raw"], value="Refined")
        solve_limit = ui.number("Solver seconds", value=5, min=0.1)

        def download():
            try:
                from .solver import export

                selected = next(
                    e
                    for e in state["manifest"]["elites"]
                    if e["evaluation_id"] == cell_select.value
                )
                ui.download(
                    json.dumps(export(state["manifest"], selected), indent=2).encode(),
                    f"t01a-{selected['evaluation_id']}.json",
                )
            except Exception as exc:
                ui.notify(str(exc), type="negative")

        action_button("Export hint map", on_click=download)

        def solve_selected():
            try:
                from .worker import start_solve

                start_solve(path, cell_select.value, float(solve_limit.value))
                ui.notify("Solver started")
            except Exception as exc:
                ui.notify(str(exc), type="negative")

        action_button("Solve selected", on_click=solve_selected)
    with workspace.main("Replay"):
        replay_info = ui.label("No evaluations yet")
        replay_slider = ui.slider(min=0, max=1, value=0, step=1).classes("w-full")
        replay_mode = ui.toggle(["Refined", "Raw"], value="Refined")
        replay_routes = ui.checkbox("Show routes")
        with ui.row():
            action_button(
                "Previous",
                on_click=lambda: replay_slider.set_value(max(0, replay_slider.value - 1)),
            )
            action_button(
                "Play / pause", on_click=lambda: state.update(playing=not state["playing"])
            )
            action_button(
                "Next",
                on_click=lambda: replay_slider.set_value(
                    min(state["replay_max"], replay_slider.value + 1)
                ),
            )
            speed = ui.select([0.5, 1, 2, 4], value=1, label="Speed")
        replay_plot = ui.plotly(candidate_map(None)).classes("w-full grow")
    with workspace.main("Compare"):
        compare_select = ui.select({}, multiple=True, label="Up to three elites").classes("w-full")
        compare_mode = ui.toggle(["Refined", "Raw"], value="Refined")
        compare_content = ui.row().classes("w-full items-start")
    with workspace.main("Statistics"):
        history_plot = ui.plotly(figure("Search history")).classes("w-full")
        summary = ui.label().classes("whitespace-pre-line")
        comparison = ui.select({}, label="Compare with saved run").classes("w-full")
        comparison_text = ui.label().classes("whitespace-pre-line")

    def update_plot(widget, fig):
        widget.figure = fig
        widget.update()

    def map_figure(record, mode, routes=False, title="Candidate"):
        raw = record.get("raw") or {}
        refined = record.get("refined") or {}
        fig = candidate_map(raw if mode == "Raw" else refined, title=title)
        spec = record.get("specification") or {}
        floor = spec.get("floor") or {}
        if floor.get("width") and floor.get("length"):
            fig.update_xaxes(range=[0, floor["width"]])
            fig.update_yaxes(range=[0, floor["length"]])
        if mode == "Refined" and raw and refined:
            kept = {(p["room_id"], p["hint_index"]) for p in refined.get("points", [])}
            removed = [
                p for p in raw.get("points", []) if (p["room_id"], p["hint_index"]) not in kept
            ]
            if removed:
                fig.add_scatter(
                    x=[p["x"] for p in removed],
                    y=[p["y"] for p in removed],
                    mode="markers",
                    name="Removed hints",
                    marker=dict(symbol="circle-open", size=14, color="#aeb9c4"),
                )
        if routes:
            result = (record.get("circulation") or {}).get("result") or {}
            for route in (result.get("final_circulation") or {}).get("routes", []):
                nodes = route.get("nodes", [])
                fig.add_scatter(
                    x=[p["x"] for p in nodes],
                    y=[p["y"] for p in nodes],
                    mode="lines",
                    name=route.get("rule_name", "Route"),
                    opacity=0.6,
                )
        return fig

    def render_archive():
        data = state["manifest"]
        dims = data.get("dimensions", [1, 1, 1])
        z = [[None] * dims[0] for _ in range(dims[1])]
        for elite in data.get("elites", []):
            x, y, h = elite["cell"]
            if h == hallway.value:
                z[y][x] = elite["score"]
        fig = figure("Elite quality by relative position")
        fig.add_trace(
            go.Heatmap(
                z=z,
                zmin=0,
                zmax=100,
                colorscale="Viridis",
                text=[[f"{v:.1f}" if v is not None else "" for v in row] for row in z],
                texttemplate="%{text}",
                hoverongaps=False,
            )
        )

        def intervals(n):
            return [f"{(-1 + 2 * i / n):.2f} to {(-1 + 2 * (i + 1) / n):.2f}" for i in range(n)]

        applicable = data.get("relative_applicable", True)
        changed = {event["evaluation_id"] for event in data.get("last_archive_events", [])}
        highlighted = [
            e
            for e in data.get("elites", [])
            if e["evaluation_id"] in changed and e["cell"][2] == hallway.value
        ]
        if highlighted:
            fig.add_scatter(
                x=[e["cell"][0] for e in highlighted],
                y=[e["cell"][1] for e in highlighted],
                mode="markers",
                name="Last batch changes",
                hoverinfo="skip",
                marker=dict(symbol="square-open", size=28, color="white", line=dict(width=2)),
            )
        fig.update_xaxes(
            title="Private relative to public: left to right" if applicable else "N/A",
            tickmode="array",
            tickvals=list(range(dims[0])),
            ticktext=intervals(dims[0]) if applicable else ["N/A"],
        )
        fig.update_yaxes(
            title="Private relative to public: front to rear" if applicable else "N/A",
            tickmode="array",
            tickvals=list(range(dims[1])),
            ticktext=intervals(dims[1]) if applicable else ["N/A"],
        )
        update_plot(archive_plot, fig)
        options = {
            e["evaluation_id"]: f"Cell {e['cell']} · #{e['evaluation_id']} · {e['score']:.1f}"
            for e in data.get("elites", [])[:100]
        }
        selected = next((e for e in data.get("elites", []) if e["cell"] == state["selected"]), None)
        if selected:
            options[selected["evaluation_id"]] = (
                f"Cell {selected['cell']} / #{selected['evaluation_id']} / {selected['score']:.1f}"
            )
        cell_select.set_options(options)
        compare_select.set_options(options)
        if state["selected"] is not None:
            replacement = next(
                (e for e in data.get("elites", []) if e["cell"] == state["selected"]), None
            )
            if replacement and cell_select.value != replacement["evaluation_id"]:
                cell_select.set_value(replacement["evaluation_id"])
        elite = next(
            (e for e in data.get("elites", []) if e["evaluation_id"] == cell_select.value), None
        )
        details = (
            {k: elite[k] for k in ("evaluation_id", "score", "measures", "cell")} if elite else {}
        )
        if elite:
            if not data.get("relative_applicable", True):
                details["measures"] = ["N/A", "N/A", elite["measures"][2]]
            details["evaluators"] = {
                e["evaluator_key"]: e.get("raw_score")
                for e in (elite["record"].get("scoring") or {}).get("evaluator_results", [])
            }
        archive_info.set_text(json.dumps(details, indent=2))
        selected_context.set_text(
            f"Cell {elite['cell']} | evaluation {elite['evaluation_id']} | score {elite['score']:.1f}"
            if elite
            else "Select an archive cell"
        )
        update_plot(
            archive_map,
            map_figure(elite["record"], archive_mode.value, title="Selected elite")
            if elite
            else candidate_map(None, title="Selected elite"),
        )

    def render_replay():
        count = state["manifest"].get("evaluated", 0)
        if not count:
            return
        state["replay_max"] = max(0, count - 1)
        replay_slider.props(f"max={max(1, state['replay_max'])}")
        row = next(
            islice(storage.observations(path), min(int(replay_slider.value), count - 1), None), None
        )
        if row is None:
            return
        replay_info.set_text(
            f"Evaluation {row['evaluation_id']} | score {row.get('score')} | "
            f"{row.get('archive_event', 'none')} | measures {row.get('measures')} | "
            f"stage seconds {row.get('timings')} | {row.get('error') or ''}"
        )
        update_plot(
            replay_plot,
            map_figure(row, replay_mode.value, replay_routes.value, title="Replay"),
        )

    def render_compare():
        compare_content.clear()
        with compare_content:
            for eid in (compare_select.value or [])[:3]:
                elite = next(
                    (e for e in state["manifest"].get("elites", []) if e["evaluation_id"] == eid),
                    None,
                )
                if elite:
                    with ui.column().classes("grow min-w-64"):
                        ui.label(f"#{eid} · {elite['score']:.1f} · {elite['measures']}")
                        ui.plotly(
                            map_figure(elite["record"], compare_mode.value, title=f"Elite {eid}")
                        ).classes("w-full")

                        def export_comparison(selected=elite):
                            try:
                                from .solver import export

                                document = export(state["manifest"], selected)
                                ui.download(
                                    json.dumps(document, indent=2).encode(),
                                    f"t01a-{selected['evaluation_id']}.json",
                                )
                            except Exception as exc:
                                ui.notify(str(exc), type="negative")

                        def solve_comparison(selected=elite):
                            try:
                                from .worker import start_solve

                                start_solve(
                                    path, selected["evaluation_id"], float(solve_limit.value)
                                )
                                ui.notify("Solver started")
                            except Exception as exc:
                                ui.notify(str(exc), type="negative")

                        with ui.row():
                            action_button("Export", on_click=export_comparison)
                            action_button("Solve", on_click=solve_comparison)
                        for ev in (elite["record"].get("scoring") or {}).get(
                            "evaluator_results", []
                        ):
                            ui.label(f"{ev['evaluator_key']}: {ev.get('raw_score')}")
                        attempt = next(
                            (
                                v
                                for v in reversed(state["manifest"].get("solver", []))
                                if v["evaluation_id"] == eid
                            ),
                            None,
                        )
                        if attempt:
                            result = (attempt.get("result") or {}).get("result") or {}
                            ui.label(f"Solver: {result.get('status', 'error')}")
                            if result.get("floor_plan"):
                                ui.plotly(
                                    floor_plan(result["floor_plan"], title=f"Solver {eid}")
                                ).classes("w-full")

    def clicked(event):
        points = event.args.get("points", [])
        if points:
            point = points[0]
            elite = next(
                (
                    e
                    for e in state["manifest"].get("elites", [])
                    if e["cell"] == [int(point["x"]), int(point["y"]), int(hallway.value)]
                ),
                None,
            )
            if elite:
                cell_select.set_value(elite["evaluation_id"])

    archive_plot.on("plotly_click", clicked)
    hallway.on_value_change(lambda _: render_archive())
    archive_mode.on_value_change(lambda _: render_archive())

    def select_elite(event):
        elite = next(
            (e for e in state["manifest"].get("elites", []) if e["evaluation_id"] == event.value),
            None,
        )
        state["selected"] = elite["cell"] if elite else None
        render_archive()

    cell_select.on_value_change(select_elite)

    def select_compare(event):
        if len(event.value or []) > 3:
            compare_select.set_value(event.value[:3])
            ui.notify("Select at most three elites")
        render_compare()

    compare_select.on_value_change(select_compare)
    replay_slider.on_value_change(lambda _: render_replay())
    replay_mode.on_value_change(lambda _: render_replay())
    replay_routes.on_value_change(lambda _: render_replay())
    compare_mode.on_value_change(lambda _: render_compare())

    def compare_runs(_=None):
        if not comparison.value:
            comparison_text.set_text("")
            return
        try:
            other = storage.read(storage.ROOT / comparison.value)
            current = state["manifest"]
            same = (
                current.get("request") == other.get("request")
                and current.get("profile_hash") == other.get("profile_hash")
                and current.get("dimensions") == other.get("dimensions")
                and current.get("groups") == other.get("groups")
                and current["settings"]["seed"] == other["settings"]["seed"]
            )
            keys = (
                "evaluated",
                "usable",
                "elapsed",
                "best_score",
                "coverage",
                "solver_elapsed",
                "time_to_first_feasible",
            )
            comparison_text.set_text(
                (
                    "Comparable inputs and descriptors"
                    if same
                    else "Inputs, seed or descriptors differ; coverage is not comparable"
                )
                + "\nCurrent: "
                + str({k: current.get(k) for k in keys if same or k != "coverage"})
                + "\nSelected: "
                + str({k: other.get(k) for k in keys if same or k != "coverage"})
                + "\nConfigured budgets (evaluations, search seconds, solver attempts, solver seconds): "
                + str(
                    tuple(
                        current["settings"].get(k)
                        for k in ("evaluations", "seconds", "solver_attempts", "solver_seconds")
                    )
                )
                + " / "
                + str(
                    tuple(
                        other["settings"].get(k)
                        for k in ("evaluations", "seconds", "solver_attempts", "solver_seconds")
                    )
                )
            )
        except (OSError, ValueError, KeyError) as exc:
            comparison_text.set_text(str(exc))

    comparison.on_value_change(compare_runs)
    if storage.ROOT.exists():
        choices = {}
        for folder in sorted(storage.ROOT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[
            :100
        ]:
            if folder.name != run_id and (folder / "manifest.json").exists():
                try:
                    other = storage.read(folder)
                    choices[folder.name] = (
                        f"{folder.name[:8]} / {other.get('settings', {}).get('engine', '?')} / {other.get('status', '?')}"
                    )
                except (OSError, ValueError):
                    pass
        comparison.set_options(choices)

    def refresh():
        current = None
        try:
            current_path = path / "current.json"
            if current_path.exists():
                current = storage.read(path, name="current")
                if current["evaluated"] != state["latest_current"]:
                    state["latest_current"] = current["evaluated"]
                    row = current["record"]
                    live_info.set_text(
                        f"Evaluation {row['evaluation_id']} / score {row.get('score')} / {row.get('error') or 'evaluated'}"
                    )
                    update_plot(
                        live_plot,
                        map_figure(
                            row, live_mode.value, live_routes.value, title="Current candidate"
                        ),
                    )
        except (OSError, ValueError, KeyError):
            pass
        try:
            data = storage.read(path)
        except (OSError, ValueError):
            return
        state["manifest"] = data
        status.set_text(f"{data['status']} · {data.get('stop_reason', '')}")
        live = (
            current
            if data["status"] == "running" and current and current["evaluated"] >= data["evaluated"]
            else data
        )
        elapsed = live.get("elapsed", 0)
        throughput = live["evaluated"] / elapsed if elapsed else 0
        stats.set_text(
            f"Evaluated {live['evaluated']} / {data['settings']['evaluations']}\n"
            f"Usable {live['usable']} | rejected {live['rejected']}\n"
            f"Elapsed {elapsed:.1f} / {data['settings']['seconds']} s | {throughput:.1f} / s\n"
            f"Coverage {data.get('coverage', 0):.1%} | best {data.get('best_score')}\n"
            f"Stage: {live.get('stage', data['status'])}"
        )
        update_key = (data["evaluated"], data["status"], len(data.get("solver", [])))
        previous = state["last_count"]
        if (
            isinstance(previous, tuple)
            and data["evaluated"] > previous[0]
            and data.get("last_archive_events")
        ):
            archive_plot.classes(add="t01a-pulse")
            ui.timer(1.0, lambda: archive_plot.classes(remove="t01a-pulse"), once=True)
        if update_key == state["last_count"]:
            return
        state["last_count"] = update_key
        if current:
            row = current["record"]
        else:
            last = deque(storage.observations(path), maxlen=1)
            row = last[0] if last else None
        if row:
            event = next(
                (
                    e["event"]
                    for e in data.get("last_archive_events", [])
                    if e["evaluation_id"] == row["evaluation_id"]
                ),
                row.get("archive_event", "none"),
            )
            live_info.set_text(
                f"Evaluation {row['evaluation_id']} | score {row.get('score')} | {event}"
            )
            update_plot(
                live_plot,
                map_figure(row, live_mode.value, live_routes.value, title="Current candidate"),
            )
        hallway.set_options({i: str(i) for i in range(data.get("dimensions", [1, 1, 1])[2])})
        render_archive()
        render_replay()
        render_compare()
        history = data.get("history", [])
        fig = figure("Search history")
        for key in ("best_score", "mean_score", "qd_score"):
            fig.add_scatter(
                x=[h["evaluated"] for h in history], y=[h[key] for h in history], name=key
            )
        fig.add_scatter(
            x=[h["evaluated"] for h in history],
            y=[h["coverage"] for h in history],
            name="coverage",
            yaxis="y2",
        )
        fig.update_layout(
            yaxis2=dict(
                title="Coverage", overlaying="y", side="right", range=[0, 1], tickformat=".0%"
            )
        )
        update_plot(history_plot, fig)
        compact = figure("Quality and coverage")
        compact.add_scatter(
            x=[h["evaluated"] for h in history],
            y=[h["best_score"] for h in history],
            name="best score",
        )
        compact.add_scatter(
            x=[h["evaluated"] for h in history],
            y=[h["coverage"] for h in history],
            name="coverage",
            yaxis="y2",
        )
        compact.update_layout(
            yaxis2=dict(overlaying="y", side="right", range=[0, 1], tickformat=".0%")
        )
        update_plot(live_history, compact)
        compare_runs()
        attempts = data.get("solver", [])
        feasible = sum(
            (a.get("result") or {}).get("result", {}).get("status") in ("feasible", "optimal")
            for a in attempts
        )
        summary.set_text(
            f"Solver feasible: {feasible} / {len(attempts)} attempts\n"
            + json.dumps(
                {
                    k: data.get(k)
                    for k in (
                        "evaluated",
                        "usable",
                        "rejected",
                        "failed",
                        "skipped",
                        "coverage",
                        "qd_score",
                        "stage_timings",
                        "solver_elapsed",
                        "time_to_first_feasible",
                        "error",
                    )
                },
                indent=2,
            )
        )

    def toggle_live(_):
        state["last_count"] = -1
        refresh()

    def redraw_live(_):
        state["latest_current"] = -1
        toggle_live(_)

    live_mode.on_value_change(redraw_live)
    live_routes.on_value_change(redraw_live)

    def advance():
        if state["playing"]:
            if replay_slider.value >= state["replay_max"]:
                state["playing"] = False
            else:
                replay_slider.set_value(min(state["replay_max"], replay_slider.value + 1))

    tick = {"elapsed": 0.0}

    def playback():
        if state["playing"]:
            tick["elapsed"] += 0.25 * speed.value
            if tick["elapsed"] >= 1:
                tick["elapsed"] -= 1
                advance()

    ui.timer(0.25, playback)
    ui.timer(1.0, refresh)
    refresh()
