"""T02A setup and live/replay workspace, without dependencies on other trials."""
import importlib.util
import json
from pathlib import Path
import re

from nicegui import ui
from fpg_lab.database.serialization import row_document
from fpg_lab.services.common import FloorPlanTemplateService
from fpg_lab.ui.components import action_button, db_call, shell
from fpg_lab.ui.result_layout import ResultWorkspace

from . import storage
from .config import Settings, read_config


async def setup_page(runtime):
    shell("T-02-A · Sequence Pair Candidate Search", compact=True, back_link="/")
    available = importlib.util.find_spec("ribs") is not None
    if not available:
        ui.label("Install: python -m pip install -r fpg_lab/t_series/t02a/requirements.txt").classes("text-orange-300")
    try:
        templates = await db_call(runtime,lambda session:[
            row_document(r) for r in FloorPlanTemplateService(session).list(limit=500,offset=0)[0]])
    except Exception as exc:
        ui.label(str(exc)).classes("text-red-300")
        return
    default = next((r for r in templates if r["name"]=="Full Template (Default)"),
                   templates[0] if templates else None)
    with ui.element("div").classes("lab-setup-grid").style("grid-template-columns:minmax(0,1fr) minmax(300px,400px)"):
        with ui.column().classes("lab-setup-main"):
            ui.label("Floor plan request").classes("text-lg font-semibold")
            def select(event):
                selected = next((r for r in templates if r["id"]==event.value),None)
                if selected:
                    request.set_value(json.dumps(selected["template_data"],indent=2))
            template = ui.select({r["id"]:r["name"] for r in templates},
                value=default["id"] if default else None,label="Request template",on_change=select).classes("w-full")
            request = ui.textarea("Run-local request JSON",
                value=json.dumps(default["template_data"],indent=2) if default else "{}").classes("w-full").props(
                'outlined input-style="font-family:monospace; min-height:360px; max-height:55vh; overflow-y:auto"')
        with ui.column().classes("lab-setup-sidebar"):
            ui.label("Search settings").classes("text-lg font-semibold")
            ui.label("Phase 1 only · MAP-Elites + Sequence Pair").classes("lab-accent")
            with ui.grid(columns=2).classes("w-full"):
                count = ui.number("Evaluations",value=1000,min=1,precision=0).classes("w-full")
                seconds = ui.number("Seconds",value=60,min=.1).classes("w-full")
                seed = ui.number("Seed",value=42,min=0,precision=0).classes("w-full")
                batch = ui.number("Update interval",value=16,min=1,precision=0).classes("w-full")
            count.tooltip("Maximum number of candidates evaluated.")
            seconds.tooltip("Search time after preprocessing, checked between candidates.")
            batch.tooltip("Candidates per persisted progress update.")
            ui.label("Critical failures remain in the archive. Functional evaluation begins only when both critical checks pass.").classes("text-sm lab-muted")
            with ui.expansion("Trial configuration",icon="tune").classes("w-full"):
                config_text = ui.textarea("Run-local settings",value=json.dumps(read_config(),indent=2)).classes("w-full").props(
                    'outlined input-style="font-family:monospace; min-height:320px; max-height:55vh; overflow-y:auto"')
            def start():
                try:
                    from .worker import start as launch
                    from .config import validate_config
                    from fpg_lab.inputs import FloorPlanRequest
                    req=FloorPlanRequest.model_validate(json.loads(request.value)).model_dump(mode="json")
                    cfg=json.loads(config_text.value)
                    validate_config(cfg)
                    path=launch(req,cfg,Settings(int(count.value),float(seconds.value),int(seed.value),int(batch.value)),
                                {"template_id":template.value})
                    ui.navigate.to(f"/experiments/t02a/runs/{path.name}")
                except Exception as exc:
                    ui.notify(str(exc),type="negative")
            action_button("Start search",role="main",icon="play_arrow",on_click=start).classes("w-full").set_enabled(available)
    ui.label("Saved runs").classes("text-lg font-semibold")
    for path,data in storage.runs()[:30]:
        with ui.row().classes("w-full items-center justify-between"):
            ui.link(data["created_at"][:19].replace("T"," "),f"/experiments/t02a/runs/{path.name}")
            ui.label(f'{data["status"]} · {data["evaluated"]} evaluated · {data["passing_cells"]} passing cells')


async def result_page(run_id):
    if not re.fullmatch("[0-9a-f]{32}",run_id):
        shell("T02A · Run not found",back_link="/experiments/t02a")
        return
    path=storage.ROOT/run_id
    try:
        data=storage.read(path)
    except (OSError,ValueError):
        shell("T02A · Run not found",back_link="/experiments/t02a")
        return
    from . import worker
    from .visuals import archive_figure, layout_figure, parallel_figure, progress_figure
    workspace=ResultWorkspace("T-02-A · Search results",back_link="/experiments/t02a",
        views=("Archive","Parallel","Decoded layout","Hint map","Progress"),default="Archive")
    state={"data":data,"selected":None,"record":None,"follow":True,"key":None,"playing":False}
    with workspace.controls:
        status=ui.label("").classes("font-semibold")
        stats=ui.label("").classes("text-sm whitespace-pre-line")
        bar=ui.linear_progress(value=0).classes("w-full")
        stop=action_button("Cancel",role="danger",on_click=lambda:worker.cancel(path))
        ui.separator()
        follow=ui.checkbox("Follow best candidate",value=True)
        select=ui.select({},label="Archive elite").classes("w-full").props("dense outlined")
    with workspace.main("Archive"):
        archive_plot=ui.plotly(archive_figure(data)).classes("lab-primary-plot")
    with workspace.main("Parallel"):
        parallel_plot=ui.plotly(parallel_figure(data)).classes("lab-primary-plot")
    with workspace.main("Decoded layout"):
        decoded_plot=ui.plotly(layout_figure(data)).classes("lab-primary-plot")
    with workspace.main("Hint map"):
        hint_plot=ui.plotly(layout_figure(data,hints=True)).classes("lab-primary-plot")
    with workspace.main("Progress"):
        progress_plot=ui.plotly(progress_figure(data)).classes("w-full").style("height:420px")
        details=ui.label("").classes("text-sm whitespace-pre-line")
    with workspace.context("Decoded layout"):
        route_select=ui.select({},label="Circulation route").classes("w-full")
        route_detail=ui.label("").classes("text-sm whitespace-pre-line")
        sequence_text=ui.label("").classes("text-xs whitespace-pre-line break-all")
    with workspace.context("Hint map"):
        snap_detail=ui.label("").classes("text-sm whitespace-pre-line")
    with workspace.context("Archive"):
        archive_detail=ui.label("").classes("text-sm whitespace-pre-line")
    with workspace.context("Parallel"):
        parallel_detail=ui.label("").classes("text-sm whitespace-pre-line")
    with workspace.context("Progress"):
        ui.label("Provisional cells may evolve into passing cells. Coverage includes both.").classes("text-sm lab-muted")
    with workspace.controls:
        with ui.row().classes("w-full items-center"):
            ui.label("Replay evaluation").classes("text-sm")
            play=action_button("Play",role="general")
        slider=ui.slider(min=1,max=max(1,data["evaluated"]),value=1).classes("w-full")
        score_detail=ui.label("").classes("text-sm whitespace-pre-line")
    def update_plot(plot,fig):
        plot.figure=fig
        plot.update()
    def show_route():
        record=state["record"]
        if record is None:
            return
        routes=(record["scores"].get("circulation") or {}).get("routes",[])
        index=route_select.value if isinstance(route_select.value,int) else 0
        if routes and index<len(routes):
            r=routes[index]
            route_detail.set_text((" → ".join(r["rooms"])+f'\nDistance: {r["distance"]:.1f} units\nCost: {r["cost"]:.1f}') if r["reachable"] else "Unreachable")
        else:
            route_detail.set_text("Not evaluated")
        if workspace.active_view=="Decoded layout":
            update_plot(decoded_plot,layout_figure(state["data"],record,route_index=index))
    def inspect(number):
        d=state["data"]
        if not number or not 1<=number<=len(d["offsets"]):
            return
        if state["selected"]==number:
            return
        r=storage.observation(path,d["offsets"][number-1])
        state.update(selected=number,record=r)
        slider.set_value(number)
        s=r["scores"]
        score_detail.set_text(f'Evaluation {number} · {r["mutation"]}\nParent: {r["parent_id"] or "none"}\n'
            f'Score: {s["score"]:.3f}/100\nCritical: {s["critical_score"]:.3f}/50\n'
            + (f'Functional: {s["functional_score"]:.2f}/50\n' if s["passed"] else "Functional: skipped\n")
            + "\n".join(f"{k}: {100*v:.1f}%" for k,v in s["critical"].items())
            + ("\n"+"\n".join(f"{k}: {100*v:.1f}%" for k,v in s["functional"].items()) if s["functional"] else ""))
        descriptor="\n".join(f'{a["label"]}: {v:.3f}' if a["applicable"] else f'{a["label"]}: N/A'
                             for a,v in zip(d["axes"],r["measures"]))
        archive_detail.set_text(f'Cell {r["cell"]} · {r["outcome"]}\n'+descriptor)
        parallel_detail.set_text(descriptor)
        sequence_text.set_text("Sequence 1: "+", ".join(r["first"])+"\nSequence 2: "+", ".join(r["second"]))
        snaps=r["snapping"]
        snap_detail.set_text(f'Mean snap: {sum(p["distance"] for p in snaps)/len(snaps):.2f} units\n'
            f'Maximum snap: {max(p["distance"] for p in snaps):.2f} units\n'
            f'Collision repairs: {sum(p["collision_repaired"] for p in snaps)}\n'
            +"\n".join(f'{p["room_id"]}: {p["distance"]:.2f}' for p in snaps))
        routes=(s.get("circulation") or {}).get("routes",[])
        route_select.set_options({i:f'{r["source"]} → {r["target"]}' + ("" if r["reachable"] else " · unreachable")
                                  for i,r in enumerate(routes)},value=0 if routes else None)
        show_route()
        if workspace.active_view=="Hint map":
            update_plot(hint_plot,layout_figure(d,r,hints=True))
    def choose(number):
        if number is None or number==state["selected"]:
            return
        follow.set_value(False)
        inspect(int(number))
    select.on_value_change(lambda e:choose(e.value))
    slider.on_value_change(lambda e:choose(int(e.value)))
    route_select.on_value_change(lambda _:show_route())
    def toggle_play():
        state["playing"]=not state["playing"]
        follow.set_value(False)
        play.set_text("Pause" if state["playing"] else "Play")
    play.on_click(toggle_play)
    def tick():
        if state["playing"]:
            n=(state["selected"] or 0)+1
            if n>state["data"]["evaluated"]:
                state["playing"]=False
                play.set_text("Play")
            else:
                inspect(n)
    def render():
        d=state["data"]
        view=workspace.active_view
        if view=="Archive":
            update_plot(archive_plot,archive_figure(d))
        elif view=="Parallel":
            update_plot(parallel_plot,parallel_figure(d))
        elif view=="Decoded layout":
            show_route()
        elif view=="Hint map":
            update_plot(hint_plot,layout_figure(d,state["record"],hints=True))
        else:
            update_plot(progress_plot,progress_figure(d))
            details.set_text("\n".join(f"{k}: {v}" for k,v in d["lifecycle"].items())+"\n\n"+
                "\n".join(f"{k}: {v:.3f} s" for k,v in d["stage_timings"].items()))
    def refresh(force=False):
        try:
            d=storage.read(path)
            state["data"]=d
            running=d["status"]=="running" and worker.active(path)
            display_status=d["status"] if d["status"]!="running" or running else "interrupted"
            status.set_text(display_status.capitalize())
            stop.set_visibility(running)
            bar.set_value(min(1,d["evaluated"]/d["settings"]["evaluations"]))
            elapsed=d["elapsed"]
            best=d["best_score"]
            stats.set_text(f'{d["evaluated"]}/{d["settings"]["evaluations"]} evaluations\n'
                f'{elapsed:.2f}s · {d["evaluated"]/elapsed if elapsed else 0:.1f}/s\n'
                f'Passing: {d["passed"]} · Provisional: {d["provisional"]}\n'
                f'Cells: {len(d["elites"])}/{d["capacity"]} · {d["coverage"]:.1%}\n'
                f'Passing cells: {d["passing_cells"]}\n'
                + (f'Best score: {best:.2f}' if best is not None else "Best score: —")
                + (f'\n{d["error"]}' if d["error"] else ""))
            key=(d["evaluated"],d["status"])
            if key==state["key"] and not force:
                return
            state["key"]=key
            slider._props["max"]=max(1,d["evaluated"])
            slider.update()
            choices={e["evaluation_id"]:f'{e["evaluation_id"]} · {e["score"]:.3f} · '+("pass" if e["passed"] else "provisional")
                     for e in d["elites"]}
            # Do not trigger manual selection when rebuilding options.
            select.set_options(choices,value=state["selected"] if state["selected"] in choices else None)
            if follow.value and d["elites"]:
                inspect(d["elites"][0]["evaluation_id"])
            elif state["selected"] is None and d["evaluated"]:
                inspect(1)
            render()
        except (OSError,ValueError,KeyError,IndexError) as exc:
            ui.notify(str(exc),type="negative")
    workspace.on_view_change=lambda _:render()
    def click(event):
        try:
            number=event.args["points"][0]["customdata"]
            if number:
                choose(int(number))
                workspace.select_view("Decoded layout")
        except (KeyError,TypeError,IndexError):
            pass
    archive_plot.on("plotly_click",click)
    ui.timer(.35,tick)
    ui.timer(1.,refresh)
    refresh(True)
