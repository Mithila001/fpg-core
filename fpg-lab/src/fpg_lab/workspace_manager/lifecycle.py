"""Own the single workspace server attached to the current dashboard."""

import os
import secrets
import socket
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException
from threading import Lock

from fpg_lab.foundation.settings import SOURCE_ROOT


def worker_command(workspace, *args):
    return [sys.executable, "-E", "-m", "fpg_lab.workspace_manager.worker", workspace.id, *args]


class WorkspaceServer:
    def __init__(self, workspace, dashboard_url):
        self.workspace = workspace
        self.token = secrets.token_urlsafe(24)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        environment = {
            **os.environ, "FPG_LAB_DASHBOARD": dashboard_url,
            "FPG_LAB_SERVER_TOKEN": self.token,
        }
        for setting in ("NICEGUI_HOST", "NICEGUI_PORT", "NICEGUI_PROTOCOL"):
            environment.pop(setting, None)
        self.process = subprocess.Popen(
            worker_command(workspace, "serve", str(self.port)), cwd=SOURCE_ROOT,
            env=environment, stdin=subprocess.PIPE,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )

    def request(self, method, endpoint):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=1)
        try:
            connection.request(method, f"/_fpg_workspace/{endpoint}",
                               headers={"X-FPG-Workspace": self.token})
            response = connection.getresponse()
            return response.status, response.read().decode()
        except (OSError, HTTPException, UnicodeError):
            return 0, ""
        finally:
            connection.close()

    def ready(self):
        return (self.process.poll() is None
                and self.request("GET", "ready") == (200, self.workspace.id))

    def release_owner(self):
        self.process.stdin.close()


class WorkspaceManager:
    def __init__(self, dashboard_url):
        self.dashboard_url = dashboard_url
        self._server = None
        self._lock = Lock()
        self._closed = False

    def open(self, workspace, route, *, restart=False):
        with self._lock:
            if self._closed:
                raise RuntimeError("Lab is shutting down")
            server = self._server
            if server and server.process.poll() is not None:
                server.release_owner()
                self._server = server = None
            if server and (restart or server.workspace.id != workspace.id or not server.ready()):
                self._switch_off(server)
                self._server = server = None
            if server is None:
                server = self._server = WorkspaceServer(workspace, self.dashboard_url)
                try:
                    deadline = time.monotonic() + 30
                    while not server.ready():
                        if (exit_code := server.process.poll()) is not None:
                            raise RuntimeError(
                                f"{workspace.id.upper()} exited during startup (code {exit_code}). "
                                "Check the Lab terminal for the import or port error."
                            )
                        if time.monotonic() >= deadline:
                            raise RuntimeError(f"{workspace.id.upper()} did not start within 30 seconds. "
                                               "Check the Lab terminal for details.")
                        time.sleep(0.1)
                except BaseException:
                    server.release_owner()
                    try:
                        server.process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        # No page has been handed out while startup is pending.
                        server.process.kill()
                        server.process.wait()
                    self._server = None
                    raise
            return f"http://127.0.0.1:{server.port}{route}"

    def _switch_off(self, server):
        status, _ = server.request("POST", "stop")
        if status == 409:
            raise RuntimeError(f"{server.workspace.id.upper()} has an active run. "
                               "Wait for it to finish or cancel it in the experiment before switching.")
        if status != 204 and server.process.poll() is None:
            raise RuntimeError(f"{server.workspace.id.upper()} did not accept shutdown. "
                               "Retry after checking the Lab terminal.")
        server.release_owner()
        try:
            server.process.wait(timeout=10)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{server.workspace.id.upper()} is still shutting down. Retry shortly.") from exc

    def close(self):
        with self._lock:
            self._closed = True
            if self._server:
                self._server.release_owner()
                self._server.process.wait()
                self._server = None
