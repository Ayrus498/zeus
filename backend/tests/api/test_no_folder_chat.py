"""A chat needs no folder. It lives in a hidden scratch project; the first time the agent needs files they are saved in the chat's own folder (named in the chat),
and the folder button under the prompt box moves the conversation to a folder of the user's own."""
from pathlib import Path

from app.core import config

from .scripted_ollama import MODEL, api, project, run_prompt   # noqa: F401  (the fixture: a scripted Ollama that can make a create_file call)


def new_chat(api, trusted=True):
    s = api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()
    if trusted:                                                                         # (the default asks before every write: the tests would wait for an answer)
        api.put(f"/api/projects/{s['project_id']}/permissions", json={"mode": "trusted"})
    return s


def run(api, sid, text):
    return run_prompt(api, sid, text)


def test_a_chat_without_a_folder_lives_in_a_hidden_scratch_project(api):
    s = new_chat(api)
    assert Path(config.SCRATCH_DIR).is_dir()
    assert api.get("/api/projects").json() == []                                         # never listed as a project
    assert api.app.state.projects.get(s["project_id"])["scratch"] is True
    assert api.post("/api/projects", json={"path": str(config.SCRATCH_DIR)}).status_code == 400   # and cannot be added as one


def test_plain_conversation_makes_no_folder(api):
    s = new_chat(api)
    evs = run(api, s["id"], "hello there")
    assert evs[-1]["status"] == "completed" and not config.chat_workspace(s["id"]).exists()


def test_creating_a_file_saves_it_in_the_chats_own_folder_and_says_where(api):
    s = new_chat(api)
    ws = config.chat_workspace(s["id"])
    assert str(ws).endswith(f"workspace/chat-{s['id']}/src")                              # <app data>/workspace/chat-<id>/src
    evs = run(api, s["id"], "TOOL please create hello.py")
    assert (ws / "hello.py").read_text() == "print(1)" and evs[-1]["status"] == "completed"
    notes = [e["text"] for e in evs if e["type"] == "notice"]
    assert any(str(ws) in n and "folder button" in n for n in notes), notes               # the chat says where the files went
    assert not any(e["type"] in ("workspace_request", "workspace_set") for e in evs)       # nothing is asked: it just works
    assert api.get("/api/projects").json() == []                                           # no project was made for it
    assert api.get(f"/api/sessions/{s['id']}/workspace").json()["folder"] is False        # the chat stays a chat with no folder of its own choosing


def test_the_agent_is_told_the_path_and_to_report_it(api):
    s = new_chat(api)
    run(api, s["id"], "hello there")
    system = api.seen[-1][0]["content"]
    ws = str(config.chat_workspace(s["id"]))
    assert ws in system and "FULL path" in system and "folder button under the prompt box" in system


def test_the_notice_comes_once_when_the_folder_is_made_not_on_every_run(api):
    s = new_chat(api)
    first = run(api, s["id"], "TOOL create hello.py")
    assert any(e["type"] == "notice" and "saves its files in" in e["text"] for e in first)
    second = run(api, s["id"], "TOOL create hello.py")                                     # a later run in the same chat (the file exists: the tool refuses to overwrite, which is fine)
    assert not any(e["type"] == "notice" and "saves its files in" in e["text"] for e in second)


def test_each_chat_has_its_own_folder(api):
    a, b = new_chat(api), new_chat(api)
    run(api, a["id"], "TOOL create hello.py")
    run(api, b["id"], "TOOL create hello.py")
    assert (config.chat_workspace(a["id"]) / "hello.py").exists() and (config.chat_workspace(b["id"]) / "hello.py").exists()
    assert config.chat_workspace(a["id"]) != config.chat_workspace(b["id"])


def test_the_workspace_endpoint_says_where_a_chat_works(api):
    s = new_chat(api)
    w = api.get(f"/api/sessions/{s['id']}/workspace").json()
    assert w == {"folder": False, "name": None, "path": str(config.chat_workspace(s["id"])), "exists": False, "project_id": None}
    run(api, s["id"], "TOOL create hello.py")
    assert api.get(f"/api/sessions/{s['id']}/workspace").json()["exists"] is True
    p = project(api, "mywork")
    ins = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    w = api.get(f"/api/sessions/{ins['id']}/workspace").json()
    assert w["folder"] is True and w["name"] == "mywork" and w["path"] == p["path"] and w["project_id"] == p["id"]
    assert api.get("/api/sessions/99999/workspace").status_code == 404


def test_the_folder_button_moves_a_chat_to_a_project_and_back(api):
    s = new_chat(api)
    target = project(api, "mywork")
    api.put(f"/api/projects/{target['id']}/permissions", json={"mode": "trusted"})
    r = api.put(f"/api/sessions/{s['id']}/project", json={"project_id": target["id"]})
    assert r.status_code == 200 and r.json()["project"]["id"] == target["id"] and r.json()["session"]["project_id"] == target["id"]
    evs = run(api, s["id"], "TOOL create hello.py")                                        # now it works in that folder
    assert (Path(target["path"]) / "hello.py").read_text() == "print(1)" and not config.chat_workspace(s["id"]).exists()
    assert not any(e["type"] == "notice" and "saves its files in" in e["text"] for e in evs)
    back = api.put(f"/api/sessions/{s['id']}/project", json={}).json()                     # no folder again
    assert back["project"]["scratch"] is True and back["session"]["project_id"] == back["project"]["id"]
    assert api.get("/api/state").json()["state"]["session"]["id"] == s["id"]


def test_a_folder_can_be_opened_straight_from_a_path_and_a_bad_one_is_refused(api):
    s = new_chat(api)
    d = api.tmp / "fromdisk"
    d.mkdir()
    r = api.put(f"/api/sessions/{s['id']}/project", json={"path": str(d)})
    assert r.status_code == 200 and r.json()["project"]["path"] == str(d.resolve())
    assert [p["path"] for p in api.get("/api/projects").json()] == [str(d.resolve())]
    bad = api.put(f"/api/sessions/{s['id']}/project", json={"path": "/definitely/not/here"})
    assert bad.status_code == 400
    assert api.put(f"/api/sessions/{s['id']}/project", json={"project_id": 99999}).status_code == 404
    assert api.put("/api/sessions/99999/project", json={}).status_code == 404


def test_a_conversation_that_is_answering_is_not_moved(api):
    s = new_chat(api)
    target = project(api, "mywork")
    from app.toolchain.permissions import PermissionManager
    from app.workspace.runtime import SessionRuntime
    rt = SessionRuntime(s["id"], PermissionManager("approval", {}))
    import asyncio
    rt.task = asyncio.new_event_loop().create_future()                                     # a task that has not finished
    api.app.state.runtimes[s["id"]] = rt
    r = api.put(f"/api/sessions/{s['id']}/project", json={"project_id": target["id"]})
    assert r.status_code == 409 and "working on this conversation" in r.json()["detail"]
