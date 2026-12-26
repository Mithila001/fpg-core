"""Serve experiment routes and watch the owning dashboard's process pipe."""

import asyncio
import os
import sys
from importlib import import_module
from threading import Event, Thread

from fpg_lab.foundation.activity import activity


def serve(workspace, port):
    from fastapi import Request, Response
    from nicegui import app, background_tasks, ui

    token = os.environ["FPG_LAB_SERVER_TOKEN"]

    def response(request, status, content=""):
        if request.headers.get("X-FPG-Workspace") != token:
            return Response(status_code=404)
        return Response(content=content, status_code=status)

    @app.get("/_fpg_workspace/ready")
    def ready(request: Request):
        return response(request, 200, workspace.id)

    @app.post("/_fpg_workspace/stop")
    async def stop(request: Request):
        if request.headers.get("X-FPG-Workspace") != token:
            return Response(status_code=404)
        if not activity.close_if_idle():
            return Response(status_code=409)
        app.shutdown()
        return Response(status_code=204)

    owner_gone = Event()

    def read_pipe():
        try:
            while os.read(sys.stdin.fileno(), 1):
                pass
        finally:
            owner_gone.set()

    async def watch_owner():
        while not owner_gone.is_set() or not activity.close_if_idle():
            await asyncio.sleep(0.25)
        app.shutdown()

    def start_watch():
        Thread(target=read_pipe, name="dashboard-owner", daemon=True).start()
        background_tasks.create(watch_owner())

    app.on_startup(start_watch)
    for experiment in workspace.experiments:
        if experiment.route:
            import_module(experiment.module).register_pages()

    @ui.page("/")
    def home():
        ui.navigate.to(os.environ["FPG_LAB_DASHBOARD"])

    ui.run(host="127.0.0.1", port=port, reload=False, show=False,
           title=f"FPG Lab · {workspace.id.upper()}", dark=True, fastapi_docs=False)
