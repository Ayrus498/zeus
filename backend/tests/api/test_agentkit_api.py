"""Agents and skills through the API, and starting a chat with an agent."""
from pathlib import Path

from app.workspace.zeusdir import zeus_home

import pytest

@pytest.fixture(autouse=True)
def no_builtin_skills(monkeypatch, tmp_path_factory):
    """These tests are about the skills a user and a project save; the ones that come with Zeus-Agent are tested in test_skills.py."""
    from app.workspace import agentkit
    monkeypatch.setattr(agentkit, "BUILTIN_DIR", tmp_path_factory.mktemp("nobuiltin"))



def project(client, tmp_path, name="p"):
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    return client.post("/api/projects", json={"path": str(d)}).json()


def item(**k):
    return {"name": "Reviewer", "description": "Reviews diffs", "instructions": "Be strict.", **k}


def test_save_list_delete_in_both_scopes(client, tmp_path):
    p = project(client, tmp_path)
    a = client.post("/api/agents", json=item(scope="project", project_id=p["id"], tools=["read_file"])).json()
    assert a["slug"] == "reviewer" and Path(a["path"]) == Path(p["path"]) / ".zeus" / "agents" / "reviewer.md"
    s = client.post("/api/skills", json=item(name="Style Guide", scope="user")).json()
    assert Path(s["path"]) == zeus_home() / "skills" / "style-guide" / "SKILL.md"
    lib = client.get(f"/api/kit?project_id={p['id']}").json()
    assert [x["slug"] for x in lib["agents"]] == ["reviewer"] and [x["slug"] for x in lib["skills"]] == ["style-guide"] and lib["project"] is True
    assert client.delete(f"/api/agents/project/reviewer?project_id={p['id']}").status_code == 200
    assert client.delete(f"/api/skills/user/style-guide").status_code == 200
    assert client.get(f"/api/kit?project_id={p['id']}").json()["agents"] == []
    assert client.delete(f"/api/agents/project/reviewer?project_id={p['id']}").status_code == 404


def test_project_scope_needs_a_real_folder(client):
    r = client.post("/api/agents", json=item(scope="project"))
    assert r.status_code == 400 and "project folder" in r.json()["detail"]
    chat = client.post("/api/sessions", json={"project_id": None}).json()                 # a chat with no folder yet
    r = client.post("/api/agents", json=item(scope="project", project_id=chat["project_id"]))
    assert r.status_code == 400
    assert client.post("/api/agents", json=item(scope="user", project_id=chat["project_id"])).status_code == 200       # all projects still works


def test_bad_input_is_a_400(client, tmp_path):
    assert client.post("/api/agents", json=item(name="", scope="user")).status_code == 400
    assert client.post("/api/agents", json=item(scope="user", tools=["nope"])).status_code == 400
    assert client.post("/api/agents", json=item(scope="elsewhere")).status_code == 400
    client.post("/api/agents", json=item(scope="user"))
    assert client.post("/api/agents", json=item(scope="user")).status_code == 400          # exists
    assert client.post("/api/agents", json=item(scope="user", overwrite=True)).status_code == 200


def test_a_chat_remembers_its_agent_and_the_file_mirror_keeps_it(client, tmp_path):
    p = project(client, tmp_path)
    client.post("/api/agents", json=item(scope="user"))
    sess = client.post("/api/sessions", json={"project_id": p["id"], "agent": "reviewer", "model": "m"}).json()
    assert sess["agent"] == "reviewer"
    client.app.state.zfiles.flush()
    import json
    doc = json.loads(next((Path(p["path"]) / ".zeus" / "chat" / "sessions").glob("*.json")).read_text())
    assert doc["agent"] == "reviewer"
