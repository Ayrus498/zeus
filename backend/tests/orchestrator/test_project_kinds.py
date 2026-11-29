"""Normal (chat) projects and Orchestrator projects are kept apart; a normal project below the Orchestrator's workspace folder can become an Orchestrator project."""
from pathlib import Path

import pytest

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401


@pytest.fixture
def ws(api):
    w = api.tmp / "workspace_root"
    w.mkdir()
    api.ws = w
    return w


def names(items):
    return sorted(p["name"] for p in items)


def test_no_workspace_until_one_is_chosen(api):
    got = api.get("/api/orchestrator/workspace").json()
    assert got == {"workspace": None, "workspaces": [], "projects": [], "candidates": []}
    assert api.post("/api/orchestrator/projects", json={"name": "x"}).status_code == 409


def test_choosing_a_workspace_folder(api, ws):
    got = api.put("/api/orchestrator/workspace", json={"path": str(ws)}).json()
    assert got["workspace"] == str(ws.resolve())
    assert api.get("/api/orchestrator/workspace").json()["workspace"] == str(ws.resolve())
    assert api.put("/api/orchestrator/workspace", json={"path": str(ws / "nope")}).status_code == 400
    assert api.put("/api/orchestrator/workspace", json={"path": "relative/dir"}).status_code == 400
    assert api.put("/api/orchestrator/workspace", json={"path": str(ws)}, headers={"origin": "https://evil.example"}).status_code == 403


def test_a_new_orchestrator_project_is_made_in_the_workspace_and_not_listed_with_the_chat_projects(api, ws):
    api.put("/api/orchestrator/workspace", json={"path": str(ws)})
    r = api.post("/api/orchestrator/projects", json={"name": "calc"})
    assert r.status_code == 200 and r.json()["project"]["kind"] == "orchestrator" and (ws / "calc").is_dir()
    assert names(r.json()["projects"]) == ["calc"]
    chat = project(api, "notes")                                                         # a normal project
    assert names(api.get("/api/projects").json()) == ["notes"]                            # the chat list has only the normal ones (the default)
    assert names(api.get("/api/projects?kind=orchestrator").json()) == ["calc"]
    assert names(api.get("/api/projects?kind=all").json()) == ["calc", "notes"]
    assert api.get("/api/projects?kind=bogus").status_code == 400
    assert chat["kind"] == "chat"
    assert api.post("/api/orchestrator/projects", json={"name": "calc"}).status_code == 400       # it exists


def test_an_existing_folder_must_be_inside_the_workspace(api, ws):
    api.put("/api/orchestrator/workspace", json={"path": str(ws)})
    inside = ws / "legacy"
    inside.mkdir()
    r = api.post("/api/orchestrator/projects", json={"path": str(inside)})
    assert r.status_code == 200 and r.json()["project"]["kind"] == "orchestrator"
    outside = api.tmp / "elsewhere"
    outside.mkdir()
    assert api.post("/api/orchestrator/projects", json={"path": str(outside)}).status_code == 400
    assert api.post("/api/orchestrator/projects", json={"path": str(ws)}).status_code == 400    # the workspace itself is not a project
    assert api.post("/api/orchestrator/projects", json={}).status_code == 400


def test_a_normal_project_below_the_workspace_can_become_an_orchestrator_project_and_back(api, ws):
    api.put("/api/orchestrator/workspace", json={"path": str(ws)})
    below = ws / "app1"
    below.mkdir()
    p = api.post("/api/projects", json={"path": str(below)}).json()                      # added as a normal project
    far = project(api, "far")                                                            # not below the workspace
    got = api.get("/api/orchestrator/workspace").json()
    assert names(got["candidates"]) == ["app1"]                                          # only the one below the workspace is offered
    assert api.post(f"/api/orchestrator/projects/{far['id']}/adopt").status_code == 409
    r = api.post(f"/api/orchestrator/projects/{p['id']}/adopt")
    assert r.status_code == 200 and names(r.json()["projects"]) == ["app1"] and r.json()["candidates"] == []
    assert "app1" not in names(api.get("/api/projects").json())                          # it left the normal list
    assert api.post("/api/projects", json={"path": str(below)}).status_code == 409        # and cannot be opened as a normal project from there
    back = api.post(f"/api/orchestrator/projects/{p['id']}/release")
    assert back.status_code == 200 and back.json()["projects"] == [] and names(back.json()["candidates"]) == ["app1"]
    assert "app1" in names(api.get("/api/projects").json())


def test_adopting_needs_a_workspace_and_a_real_project(api, ws):
    p = project(api, "x")
    assert api.post(f"/api/orchestrator/projects/{p['id']}/adopt").status_code == 409     # no workspace chosen
    api.put("/api/orchestrator/workspace", json={"path": str(ws)})
    chat = api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()
    assert api.post(f"/api/orchestrator/projects/{chat['project_id']}/adopt").status_code == 400      # the hidden no-folder project
    assert api.post("/api/orchestrator/projects/99999/adopt").status_code == 404
    assert api.post(f"/api/orchestrator/projects/{p['id']}/adopt", headers={"origin": "https://evil.example"}).status_code == 403


def test_a_workspace_that_disappeared_is_treated_as_unset(api, ws):
    api.put("/api/orchestrator/workspace", json={"path": str(ws)})
    ws.rmdir()
    assert api.get("/api/orchestrator/workspace").json()["workspace"] is None


def test_the_conversations_of_orchestrator_projects_are_not_recent_chats(api, ws):
    api.put("/api/orchestrator/workspace", json={"path": str(ws)})
    chat_p = project(api, "chatproj")
    api.post("/api/sessions", json={"project_id": chat_p["id"], "model": MODEL})
    o = api.post("/api/orchestrator/projects", json={"name": "pipe"}).json()["project"]
    api.post("/api/sessions", json={"project_id": o["id"], "model": MODEL})
    recent = api.get("/api/sessions").json()
    assert {s["project_id"] for s in recent} == {chat_p["id"]}


def test_projects_with_a_pipeline_from_before_are_orchestrator_projects(api, ws):
    from app.workspace.projects import ProjectManager
    old = ws / "old"
    (old / ".zeus" / "orchestrator").mkdir(parents=True)
    (old / ".zeus" / "orchestrator" / "state.json").write_text("{}")
    p = api.post("/api/projects", json={"path": str(old)}).json()                        # (a plain add: kind chat...)
    pm = ProjectManager(api.app.state.db)
    assert pm.backfill_kinds() == 1                                                      # ...until the start-up check finds the pipeline
    assert pm.get(p["id"])["kind"] == "orchestrator"
    assert pm.backfill_kinds() == 0
