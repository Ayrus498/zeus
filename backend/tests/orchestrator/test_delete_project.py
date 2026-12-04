"""Deleting an Orchestrator project: forgotten here, and (only when asked, only a folder the Orchestrator itself created) its folder too."""
import time

import pytest

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import orch, run  # noqa: F401


@pytest.fixture
def ws(api):
    w = api.tmp / "anywhere"
    w.mkdir()
    api.workspace = w
    return api


def make(api_, name):
    return api_.post("/api/orchestrator/projects", json={"name": name, "parent": str(api_.workspace)}).json()["project"]


def names(api_):
    return [p["name"] for p in api_.get("/api/orchestrator/projects").json()["projects"]]


def test_a_project_is_forgotten_and_its_folder_is_left_alone(ws):
    p = make(ws, "shop")
    (ws.workspace / "shop" / "src").mkdir(exist_ok=True)
    (ws.workspace / "shop" / "src" / "app.py").write_text("print(1)")
    s = ws.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    assert names(ws) == ["shop"]
    r = ws.delete(f"/api/orchestrator/projects/{p['id']}")
    assert r.status_code == 200 and names(ws) == [] and r.json()["projects"] == []
    assert (ws.workspace / "shop" / "src" / "app.py").read_text() == "print(1)"                  # the files are untouched
    assert all(x["id"] != s["id"] for x in ws.get("/api/sessions").json())                       # its conversations are gone


def test_a_forgotten_project_stays_forgotten_until_it_is_opened_on_purpose(ws):
    p = make(ws, "old")
    (ws.workspace / "old" / ".zeus").mkdir(exist_ok=True)
    assert ws.delete(f"/api/orchestrator/projects/{p['id']}").status_code == 200
    assert names(ws) == [] and names(ws) == []                                                    # nothing brings it back by itself
    again = ws.post("/api/orchestrator/projects", json={"path": str(ws.workspace / "old")})
    assert again.status_code == 200 and names(ws) == ["old"]                                      # opened by hand: it is back


def test_the_folder_goes_too_when_asked_if_the_orchestrator_made_it(ws):
    p = make(ws, "scrap")
    (ws.workspace / "scrap" / "data.txt").write_text("x")
    other = make(ws, "keep")
    r = ws.delete(f"/api/orchestrator/projects/{p['id']}", params={"delete_files": "true"})
    assert r.status_code == 200 and not (ws.workspace / "scrap").exists() and (ws.workspace / "keep").is_dir() and names(ws) == ["keep"]
    assert ws.workspace.is_dir() and other["id"]                                                  # (only the project's own folder, never the one it was made in)


def test_an_opened_folder_goes_too_when_you_ask_but_never_a_dangerous_one(ws, tmp_path):
    (ws.workspace / "mine" / ".zeus").mkdir(parents=True)
    (ws.workspace / "mine" / "app.py").write_text("x = 1\n")
    pid = ws.post("/api/orchestrator/projects", json={"path": str(ws.workspace / "mine")}).json()["project"]["id"]
    r = ws.delete(f"/api/orchestrator/projects/{pid}", params={"delete_files": "true"})
    assert r.status_code == 200 and not (ws.workspace / "mine").exists() and names(ws) == [] and "warning" not in r.json()          # opened from anywhere: it was asked for, it goes
    (ws.workspace / "outer" / "inner" / ".zeus").mkdir(parents=True)
    (ws.workspace / "outer" / ".zeus").mkdir()
    inner = ws.post("/api/orchestrator/projects", json={"path": str(ws.workspace / "outer" / "inner")}).json()["project"]["id"]
    outer = ws.post("/api/orchestrator/projects", json={"path": str(ws.workspace / "outer")}).json()["project"]["id"]
    r = ws.delete(f"/api/orchestrator/projects/{outer}", params={"delete_files": "true"})
    assert r.status_code == 409 and "holds another project" in r.json()["detail"] and (ws.workspace / "outer" / "inner").is_dir() and len(names(ws)) == 2        # refused, nothing forgotten
    assert ws.delete(f"/api/orchestrator/projects/{outer}").status_code == 200 and (ws.workspace / "outer").is_dir() and inner     # but it can be forgotten
    (ws.workspace / "plain").mkdir()
    plain = ws.post("/api/orchestrator/projects", json={"path": str(ws.workspace / "plain")}).json()["project"]["id"]
    assert not (ws.workspace / "plain" / ".zeus").exists()
    r = ws.delete(f"/api/orchestrator/projects/{plain}", params={"delete_files": "true"})
    assert r.status_code == 409 and "no .zeus folder" in r.json()["detail"] and (ws.workspace / "plain").is_dir()                  # a folder that never was an Orchestrator folder is not removed on a tick


def test_a_folder_that_cannot_be_removed_completely_still_removes_the_project_and_says_so(ws, monkeypatch):
    p = make(ws, "stuck")
    import shutil
    monkeypatch.setattr(shutil, "rmtree", lambda path: (_ for _ in ()).throw(OSError("Permission denied: .venv/lib")))
    r = ws.delete(f"/api/orchestrator/projects/{p['id']}", params={"delete_files": "true"})
    assert r.status_code == 200 and "could not be deleted completely" in r.json()["warning"] and names(ws) == []              # gone from the panel, the leftovers named


def test_a_normal_project_a_running_project_a_stranger_and_a_missing_project_are_refused(ws, monkeypatch):
    normal = project(ws, "plain")
    assert ws.delete(f"/api/orchestrator/projects/{normal['id']}").status_code == 400
    p = make(ws, "busy")
    import app.api.routes.orchestrator as R  # noqa: F401
    assert ws.delete(f"/api/orchestrator/projects/{p['id']}", headers={"origin": "https://evil.example"}).status_code == 403
    assert ws.delete("/api/orchestrator/projects/9999").status_code == 404
    assert names(ws) == ["busy"]


def test_a_project_with_a_run_in_it_must_be_stopped_first(orch):
    import asyncio
    from app.modelconnectors.ollama.provider import OllamaProvider
    # the orch fixture's project is an Orchestrator project make a run hang and try to delete it
    inner = OllamaProvider.chat_stream

    async def hang(self, model, messages, tools, num_ctx, options=None, think=None):
        await asyncio.sleep(60)
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    orch.app.state.projects.set_kind(orch.pid, "orchestrator")
    from _pytest.monkeypatch import MonkeyPatch
    mp = MonkeyPatch()
    mp.setattr(OllamaProvider, "chat_stream", hang)
    try:
        assert orch.post(f"/api/orchestrator/{orch.pid}/stages/1/run", json={"feedback": ""}).status_code == 200
        for _ in range(100):
            if orch.get(f"/api/orchestrator/{orch.pid}").json()["running"]:
                break
            time.sleep(0.05)
        r = orch.delete(f"/api/orchestrator/projects/{orch.pid}")
        assert r.status_code == 409 and "stop it first" in r.json()["detail"]
        orch.post(f"/api/orchestrator/{orch.pid}/stop")
    finally:
        mp.undo()
    assert orch.delete(f"/api/orchestrator/projects/{orch.pid}").status_code == 200
