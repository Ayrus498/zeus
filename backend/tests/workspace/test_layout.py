"""Where things are kept (workspace/layout.py): a folder's .zeus holds that folder's chat and Orchestrator, ~/.zeus holds the tool's own configuration and the chats that have no folder, and the
database is only an index that follows the folders."""
import json
import os
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.usagelog import UsageLog
from app.api.main import create_app
from app.core import config
from app.workspace import layout, usagefiles
from app.workspace.sessions import SessionManager

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401


def make(tmp_path, name="a.db"):
    app = create_app(str(tmp_path / name))
    return TestClient(app, base_url="http://127.0.0.1:8765"), app                  # (the address the app really has: local-only routes check it)


@pytest.fixture
def home():
    return Path(os.environ["ZEUS_HOME"])


@pytest.fixture
def proj(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    return d


def say(app, sid, n=2):
    log = UsageLog(app.state.db)
    for i in range(n):
        log.record(sid, model="m1", usage={"prompt_eval_count": 10 + i, "eval_count": 5}, started=0.0, first=0.1, ended=1.0)
    app.state.zfiles.write_session(sid)


def uid_of(app, sid):
    return app.state.db.one("SELECT uid FROM sessions WHERE id=?", (sid,))["uid"]


# ------------------------------------------------------------------ the map
def test_every_path_comes_from_one_place(tmp_path):
    uid = "a" * 32
    assert layout.session_file("/p", "chat", uid) == Path("/p/.zeus/chat/sessions") / f"{uid}.json" and layout.usage_file("/p", "orchestrator", uid) == Path("/p/.zeus/orchestrator/usage") / f"{uid}.jsonl"
    assert layout.session_file("/p", "nonsense", uid).parts[-3] == "chat"                                                   # an unknown scope is the chat
    assert layout.folderless_session(uid, tmp_path) == tmp_path / "chat" / uid / "session.json" and layout.folderless_usage(uid, tmp_path) == tmp_path / "chat" / uid / "usage.jsonl"
    loc = layout.locate("/p", False, "chat", uid)
    assert loc["session"] == layout.session_file("/p", "chat", uid) and loc["base"] == Path("/p/.zeus")
    assert layout.locate("/p", True, "chat", uid, tmp_path)["session"] == layout.folderless_session(uid, tmp_path)
    assert not layout.valid_uid("../x") and layout.valid_uid(uid)


# ------------------------------------------------------------------ a folder keeps its own chat and Orchestrator
def test_the_chat_and_the_orchestrator_of_a_folder_keep_their_conversations_apart(tmp_path, proj, home):
    client, app = make(tmp_path)
    p = client.post("/api/projects", json={"path": str(proj)}).json()
    chat = SessionManager(app.state.db).create(p["id"], "A chat", MODEL)
    orch = SessionManager(app.state.db).create(p["id"], "Orchestrator", MODEL, scope="orchestrator")
    say(app, chat["id"])
    say(app, orch["id"], 3)
    assert (proj / ".zeus/chat/sessions" / f"{chat['uid']}.json").is_file() and (proj / ".zeus/chat/usage" / f"{chat['uid']}.jsonl").is_file()
    assert (proj / ".zeus/orchestrator/sessions" / f"{orch['uid']}.json").is_file() and (proj / ".zeus/orchestrator/usage" / f"{orch['uid']}.jsonl").is_file()
    assert not (proj / ".zeus/chat/sessions" / f"{orch['uid']}.json").exists() and not (proj / ".zeus/sessions").exists() and not (proj / ".zeus/usage").exists()
    assert not (home / "chat").exists()                                                       # nothing about a folder is kept in the tool's home
    client2, app2 = make(tmp_path, "new.db")                                                  # another Zeus-Agent: it opens the folder and finds both, each in its kind
    p2 = client2.post("/api/projects", json={"path": str(proj)}).json()
    rows = {r["uid"]: r for r in app2.state.db.q("SELECT uid, scope FROM sessions WHERE project_id=?", (p2["id"],))}
    assert rows[chat["uid"]]["scope"] == "chat" and rows[orch["uid"]]["scope"] == "orchestrator"
    assert app2.state.db.one("SELECT COUNT(*) AS n FROM turns")["n"] == 5


def test_the_orchestrator_finds_its_conversation_in_a_new_environment_by_its_own_id(api):
    p = project(api, "shop")
    api.app.state.projects.set_kind(p["id"], "orchestrator")
    api.put(f"/api/orchestrator/{p['id']}/setup", json={"request": "a shop", "models": {"coding": MODEL, "planning": MODEL}})
    api.post(f"/api/orchestrator/{p['id']}/stages/1/run", json={"feedback": ""})
    for _ in range(100):
        v = api.get(f"/api/orchestrator/{p['id']}").json()
        if v["session_id"] and not v["running"] and v["stages"][0]["status"] == "review":
            break
        time.sleep(0.1)
    state = json.loads((Path(p["path"]) / ".zeus/orchestrator/state.json").read_text())
    uid = state["session_uid"]
    assert layout.valid_uid(uid) and (Path(p["path"]) / ".zeus/orchestrator/sessions" / f"{uid}.json").is_file()
    api.app.state.zfiles.flush()
    client2, app2 = make(api.tmp, "elsewhere.db")                                              # a different environment, a different database (other counting numbers)
    app2.state.db.x("INSERT INTO projects(name,path,last_opened) VALUES('other','/tmp/nowhere-x',0)")             # (so that ids differ)
    pid2 = client2.post("/api/projects", json={"path": p["path"]}).json()["id"]
    app2.state.projects.set_kind(pid2, "orchestrator")
    v2 = client2.get(f"/api/orchestrator/{pid2}").json()
    mine = app2.state.db.one("SELECT id, scope FROM sessions WHERE uid=?", (uid,))
    assert mine and mine["scope"] == "orchestrator" and v2["session_id"] == mine["id"]         # found by uid, whatever its number is here
    assert v2["request"] == "a shop" and v2["thread"]                                           # and the pipeline, its request and its conversation came with the folder


# ------------------------------------------------------------------ a chat with no folder
def test_a_chat_with_no_folder_lives_in_the_tools_home_under_its_own_id(api, home):
    s = api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()
    db = api.app.state.db
    uid = db.one("SELECT uid FROM sessions WHERE id=?", (s["id"],))["uid"]
    say(api.app, s["id"], 3)
    d = home / "chat" / uid
    assert (d / "session.json").is_file() and (d / "usage.jsonl").is_file() and len((d / "usage.jsonl").read_text().splitlines()) == 3
    assert not (config.SCRATCH_DIR / ".zeus").exists()                                          # (the hidden scratch folder keeps nothing)
    doc = json.loads((d / "session.json").read_text())
    assert doc["uid"] == uid
    api.app.state.zfiles.flush()
    client2, app2 = make(api.tmp, "fresh.db")                                                   # the database is lost: the chat comes back from ~/.zeus/chat/<id>
    row = app2.state.db.one("SELECT id FROM sessions WHERE uid=?", (uid,))
    assert row and app2.state.db.one("SELECT COUNT(*) AS n FROM turns WHERE session_id=?", (row["id"],))["n"] == 3
    assert client2.delete(f"/api/sessions/{row['id']}").status_code == 200
    assert not d.exists()                                                                       # deleting the chat removes its folder in ~/.zeus


def test_a_chat_that_gets_a_folder_moves_its_files_into_that_folder(api, home, tmp_path):
    s = api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()
    uid = api.app.state.db.one("SELECT uid FROM sessions WHERE id=?", (s["id"],))["uid"]
    say(api.app, s["id"], 2)
    assert (home / "chat" / uid / "session.json").is_file()
    target = tmp_path / "now-a-project"
    target.mkdir()
    p = api.post("/api/projects", json={"path": str(target)}).json()
    SessionManager(api.app.state.db).set_project(s["id"], p["id"])
    api.app.state.zfiles.flush()
    api.app.state.zfiles.write_session(s["id"])
    assert (target / ".zeus/chat/sessions" / f"{uid}.json").is_file() and len((target / ".zeus/chat/usage" / f"{uid}.jsonl").read_text().splitlines()) == 2
    assert not (home / "chat" / uid).exists()                                                   # it left the tool's home


# ------------------------------------------------------------------ the index follows the folders
def test_a_deleted_folder_disappears_with_its_history(tmp_path, proj):
    import shutil
    client, app = make(tmp_path)
    p = client.post("/api/projects", json={"path": str(proj)}).json()
    s = SessionManager(app.state.db).create(p["id"], "chat", MODEL)
    say(app, s["id"])
    app.state.db.x("INSERT INTO file_changes(session_id,project_id,path,op,created) VALUES(?,?,?,?,?)", (s["id"], p["id"], "a.py", "create", 1.0))
    keep = tmp_path / "keep"
    keep.mkdir()
    client.post("/api/projects", json={"path": str(keep)})
    shutil.rmtree(proj)                                                                         # the user deletes the folder
    assert [x["name"] for x in client.get("/api/projects").json()] == ["keep"]                  # gone from the list...
    db = app.state.db
    assert db.one("SELECT COUNT(*) AS n FROM sessions")["n"] == 0 and db.one("SELECT COUNT(*) AS n FROM turns")["n"] == 0 and db.one("SELECT COUNT(*) AS n FROM file_changes")["n"] == 0     # ...with everything that hung on it
    assert not proj.exists()                                                                    # and nothing made the folder again
    app.state.zfiles.write_session(s["id"])
    assert not proj.exists()


def test_a_deleted_orchestrator_project_is_gone_from_the_orchestrator_too(tmp_path):
    import shutil
    client, app = make(tmp_path)
    ws = tmp_path / "workspace"
    ws.mkdir()
    made = client.post("/api/orchestrator/projects", json={"name": "shop", "parent": str(ws)}).json()["project"]
    client.put(f"/api/orchestrator/{made['id']}/setup", json={"request": "a shop"})
    assert [p["name"] for p in client.get("/api/orchestrator/projects").json()["projects"]] == ["shop"]
    shutil.rmtree(ws / "shop")                                                                  # deleted in the file manager
    r = client.get("/api/orchestrator/projects").json()
    assert r["projects"] == [] and client.get(f"/api/orchestrator/{made['id']}").status_code == 404 and client.get("/api/orchestrator/studio").json()["pipelines"] == []
    assert not (ws / "shop").exists()


# ------------------------------------------------------------------ what older versions left
def test_the_old_layout_is_moved_to_the_new_one_when_the_folder_is_opened(tmp_path, proj):
    z = proj / ".zeus"
    chat_uid, orch_uid = uuid.uuid4().hex, uuid.uuid4().hex
    (z / "sessions").mkdir(parents=True)
    (z / "usage").mkdir()
    for uid, title in ((chat_uid, "An old chat"), (orch_uid, "Orchestrator")):
        (z / "sessions" / f"{uid}.json").write_text(json.dumps({"version": 1, "uid": uid, "title": title, "messages": [{"role": "user", "content": "hi"}]}))
        (z / "usage" / f"{uid}.jsonl").write_text(json.dumps({"created": 5.0, "model": "m", "prompt_tokens": 7, "completion_tokens": 3, "total_ms": 10}) + "\n")
    client, app = make(tmp_path)
    p = client.post("/api/projects", json={"path": str(proj)}).json()
    assert (z / "chat/sessions" / f"{chat_uid}.json").is_file() and (z / "orchestrator/sessions" / f"{orch_uid}.json").is_file()     # the Orchestrator's one is known by its title
    assert (z / "chat/usage" / f"{chat_uid}.jsonl").is_file() and (z / "orchestrator/usage" / f"{orch_uid}.jsonl").is_file()
    assert not (z / "sessions").exists() and not (z / "usage").exists()
    rows = {r["uid"]: r["scope"] for r in app.state.db.q("SELECT uid, scope FROM sessions WHERE project_id=?", (p["id"],))}
    assert rows == {chat_uid: "chat", orch_uid: "orchestrator"} and app.state.db.one("SELECT COUNT(*) AS n FROM turns")["n"] == 2


def test_a_file_already_in_the_new_place_is_never_overwritten_by_the_old_one(tmp_path, proj):
    z = proj / ".zeus"
    uid = uuid.uuid4().hex
    (z / "sessions").mkdir(parents=True)
    (z / "chat/sessions").mkdir(parents=True)
    (z / "sessions" / f"{uid}.json").write_text(json.dumps({"version": 1, "uid": uid, "title": "OLD", "messages": []}))
    (z / "chat/sessions" / f"{uid}.json").write_text(json.dumps({"version": 1, "uid": uid, "title": "NEW", "messages": []}))
    client, app = make(tmp_path)
    client.post("/api/projects", json={"path": str(proj)})
    assert app.state.db.one("SELECT title FROM sessions WHERE uid=?", (uid,))["title"] == "NEW" and not (z / "sessions").exists()


def test_the_tools_home_keeps_settings_and_no_projects(tmp_path, proj, home):
    client, app = make(tmp_path)
    client.put("/api/settings", json={"default_model": "qwen3:8b"})
    client.post("/api/projects", json={"path": str(proj)})
    app.state.zfiles.write_home()
    doc = json.loads((home / "settings.json").read_text())
    assert doc["default_model"] == "qwen3:8b" and "projects" not in doc
    assert sorted(p.name for p in home.iterdir() if p.is_file()) == ["settings.json"]          # (state.json appears when a client records where you were)
