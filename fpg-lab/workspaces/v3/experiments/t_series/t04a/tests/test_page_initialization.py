from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import urlopen

from fpg_lab.foundation.settings import SOURCE_ROOT
from fpg_lab.workspace_manager.discovery import discover
from fpg_lab.workspace_manager.lifecycle import WorkspaceManager


def test_t04a_routes_return_initial_documents_from_workspace_worker(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("NICEGUI_SCREEN_TEST_PORT", raising=False)
    with TemporaryDirectory(prefix=".t04a-page-test-", dir=SOURCE_ROOT) as home:
        monkeypatch.setenv("FPG_LAB_HOME", home)
        workspace = next(item for item in discover() if item.id == "v3")
        manager = WorkspaceManager("http://127.0.0.1:18765/")
        try:
            url = manager.open(workspace, "/experiments/t04a")
            base = f"{urlsplit(url).scheme}://{urlsplit(url).netloc}"
            for route, title in (
                ("/experiments/t04a", "AI Experiments"),
                ("/experiments/t04a/manual", "Independent Floor Plan Evaluation"),
                ("/experiments/t04a/ai-experiments/waiting-run", "waiting-run"),
                ("/experiments/t04a/results", "Evaluation Results"),
                ("/experiments/t04a/ai-experiments", "AI Experiments"),
            ):
                with urlopen(base + route, timeout=10) as response:
                    status = response.status
                    document = response.read().decode("utf-8")
                assert status == 200
                assert title in document
        finally:
            manager.close()

