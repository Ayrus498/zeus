"""A chat needs no folder. It lives in a hidden scratch project until the agent first needs files; then the user is asked for a folder IN THE CHAT."""
from pathlib import Path

from app.core import config

from .scripted_ollama import MODEL, api, project, run_prompt   # noqa: F401  (the fixture: a scripted Ollama that can make a create_file call)


def new_chat(api):
    return api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()


def converse(api, sid, text, answer, timeout=60):
    """Send a prompt; when the chat asks for a folder, answer with `answer` (a path, or None). Returns every event."""
    evs = []
    with api.websocket_connect(f"/ws/sessions/{sid}") as ws:
        assert ws.receive_json()["type"] == "state"
        ws.send_json({"type": "prompt", "content": text})
        while True:
            e = ws.receive_json()
            evs.append(e)
            if e["type"] == "workspace_request":
                ws.send_json({"type": "workspace_response", "id": e["id"], "path": answer.pop(0) if isinstance(answer, list) else answer})
            if e["type"] == "run_end":
                return evs


def test_a_chat_without_a_folder_lives_in_a_hidden_scratch_project(api):
    s = new_chat(api)
    assert Path(config.SCRATCH_DIR).is_dir()
    assert api.get("/api/projects").json() == []                                         # never listed as a project
    assert api.app.state.projects.get(s["project_id"])["scratch"] is True
    assert api.post("/api/projects", json={"path": str(config.SCRATCH_DIR)}).status_code == 400   # and cannot be added as one


def test_plain_conversation_never_asks_for_a_folder(api):
    s = new_chat(api)
    evs = converse(api, s["id"], "hello there", answer=None)
    assert evs[-1]["status"] == "completed" and not [e for e in evs if e["type"] == "workspace_request"]


def test_creating_a_file_asks_for_a_folder_then_works_there(api):
    target = project(api, "mywork")
    api.put(f"/api/projects/{target['id']}/permissions", json={"mode": "trusted"})
    s = new_chat(api)
    evs = converse(api, s["id"], "TOOL please create hello.py", answer=target["path"])
    ask = next(e for e in evs if e["type"] == "workspace_request")
    assert ask["tool"] == "create_file" and ask["target"] == "hello.py" and ask["home"]
    moved = next(e for e in evs if e["type"] == "workspace_set")
    assert moved["project"]["id"] == target["id"] and moved["session"]["project_id"] == target["id"]
    assert (Path(target["path"]) / "hello.py").read_text() == "print(1)"                  # the call ran in the chosen folder
    assert evs[-1]["status"] == "completed"
    assert [x["id"] for x in api.get(f"/api/sessions?project_id={target['id']}").json()] == [s["id"]]
    assert [p["id"] for p in api.get("/api/projects").json()] == [target["id"]]


def test_declining_the_folder_creates_nothing(api):
    s = new_chat(api)
    evs = converse(api, s["id"], "TOOL please create hello.py", answer=None)
    assert any(e["type"] == "workspace_request" for e in evs) and not any(e["type"] == "workspace_set" for e in evs)
    assert not any(e["type"] == "file_change" for e in evs)
    results = [e for e in evs if e["type"] == "tool_result"]
    assert results and not results[0]["ok"] and "no project folder was chosen" in results[0]["output"]
    assert api.get("/api/projects").json() == []


def test_a_wrong_folder_is_asked_again(api):
    target = project(api, "again")
    api.put(f"/api/projects/{target['id']}/permissions", json={"mode": "trusted"})
    s = new_chat(api)
    evs = converse(api, s["id"], "TOOL please create hello.py", answer=["/definitely/not/here", target["path"]])
    asks = [e for e in evs if e["type"] == "workspace_request"]
    assert len(asks) == 2 and any(e["type"] == "notice" and "Cannot use that folder" in e["text"] for e in evs)
    assert (Path(target["path"]) / "hello.py").exists()
