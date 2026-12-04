"""Normal (chat) projects and Orchestrator projects are kept apart; any folder, from any location, can be opened as an Orchestrator project; a normal project can become one and back."""
import pytest

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401


@pytest.fixture
def where(api):
    w = api.tmp / "anywhere"
    w.mkdir()
    return w


def names(items):
    return sorted(p["name"] for p in items)


def test_there_are_no_workspace_folders_and_nothing_to_set_up(api):
    assert api.get("/api/orchestrator/projects").json() == {"projects": [], "candidates": []}
    assert api.get("/api/orchestrator/workspace").status_code in (404, 405, 422)
    assert api.put("/api/orchestrator/workspace", json={"path": str(api.tmp)}).status_code in (404, 405, 422)


def test_a_new_project_is_made_in_the_folder_you_choose_and_not_listed_with_the_chat_projects(api, where):
    r = api.post("/api/orchestrator/projects", json={"name": "calc", "parent": str(where)})
    assert r.status_code == 200 and r.json()["project"]["kind"] == "orchestrator" and (where / "calc").is_dir()
    assert names(r.json()["projects"]) == ["calc"]
    chat = project(api, "notes")                                                         # a normal project
    assert names(api.get("/api/projects").json()) == ["notes"]                            # the chat list has only the normal ones (the default)
    assert names(api.get("/api/projects?kind=orchestrator").json()) == ["calc"]
    assert names(api.get("/api/projects?kind=all").json()) == ["calc", "notes"]
    assert api.get("/api/projects?kind=bogus").status_code == 400
    assert chat["kind"] == "chat"
    assert api.post("/api/orchestrator/projects", json={"name": "calc", "parent": str(where)}).status_code == 400       # it exists
    assert api.post("/api/orchestrator/projects", json={"name": "x"}).status_code == 400                                   # where?
    assert api.post("/api/orchestrator/projects", json={"name": "x", "parent": str(where / "nope")}).status_code == 400
    assert api.post("/api/orchestrator/projects", json={"name": "a/b", "parent": str(where)}).status_code == 400


def test_a_folder_from_any_location_can_be_opened(api, where):
    elsewhere = api.tmp / "some" / "deep" / "place"
    elsewhere.mkdir(parents=True)
    for d in (where / "legacy", elsewhere):
        d.mkdir(exist_ok=True)
        r = api.post("/api/orchestrator/projects", json={"path": str(d)})
        assert r.status_code == 200 and r.json()["project"]["kind"] == "orchestrator"
    assert api.post("/api/orchestrator/projects", json={"path": str(where / "missing")}).status_code == 400
    assert api.post("/api/orchestrator/projects", json={}).status_code == 400
    assert api.post("/api/orchestrator/projects", json={"path": str(where)}, headers={"origin": "https://evil.example"}).status_code == 403


def test_any_normal_project_can_become_an_orchestrator_project_and_back(api, where):
    p = project(api, "app1")
    assert names(api.get("/api/orchestrator/projects").json()["candidates"]) == ["app1"]
    r = api.post(f"/api/orchestrator/projects/{p['id']}/adopt")
    assert r.status_code == 200 and names(r.json()["projects"]) == ["app1"] and r.json()["candidates"] == []
    assert "app1" not in names(api.get("/api/projects").json())                          # it left the normal list
    back = api.post(f"/api/orchestrator/projects/{p['id']}/release")
    assert back.status_code == 200 and back.json()["projects"] == [] and names(back.json()["candidates"]) == ["app1"]
    assert "app1" in names(api.get("/api/projects").json())


def test_adopting_needs_a_real_project(api):
    p = project(api, "x")
    chat = api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()
    assert api.post(f"/api/orchestrator/projects/{chat['project_id']}/adopt").status_code == 400      # the hidden no-folder project
    assert api.post("/api/orchestrator/projects/99999/adopt").status_code == 404
    assert api.post(f"/api/orchestrator/projects/{p['id']}/adopt", headers={"origin": "https://evil.example"}).status_code == 403


def test_the_conversations_of_orchestrator_projects_are_not_recent_chats(api, where):
    chat_p = project(api, "chatproj")
    api.post("/api/sessions", json={"project_id": chat_p["id"], "model": MODEL})
    o = api.post("/api/orchestrator/projects", json={"name": "pipe", "parent": str(where)}).json()["project"]
    api.post("/api/sessions", json={"project_id": o["id"], "model": MODEL})
    recent = api.get("/api/sessions").json()
    assert {s["project_id"] for s in recent} == {chat_p["id"]}


def test_projects_with_a_pipeline_from_before_are_orchestrator_projects(api, where):
    from app.workspace.projects import ProjectManager
    old = where / "old"
    (old / ".zeus" / "orchestrator").mkdir(parents=True)
    (old / ".zeus" / "orchestrator" / "state.json").write_text("{}")
    p = api.post("/api/projects", json={"path": str(old)}).json()                        # (a plain add: kind chat...)
    pm = ProjectManager(api.app.state.db)
    assert pm.backfill_kinds() == 1                                                      # ...until the start-up check finds the pipeline
    assert pm.get(p["id"])["kind"] == "orchestrator"
    assert pm.backfill_kinds() == 0


def test_opening_a_folder_that_was_used_before_brings_its_conversations_back(api, where):
    d = where / "kept"
    (d / ".zeus" / "orchestrator").mkdir(parents=True)
    r = api.post("/api/orchestrator/projects", json={"path": str(d)})
    assert r.status_code == 200 and r.json()["project"]["kind"] == "orchestrator" and "workspace" not in r.json()["project"]
