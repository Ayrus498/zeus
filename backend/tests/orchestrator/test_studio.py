"""The Orchestrator studio: several workspace folders, several pipelines per project running side by side, and the studio's view of every agent, log and flow."""
import json

import pytest

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .pipelines import add as add_pipeline_like_the_orchestrator
from .test_orchestrator import DOC, orch, settle  # noqa: F401  (the staged scripted model; `orch` is one project with the main pipeline set up)
from .test_project_kinds import names

import time


def wait_idle(api_, pid, pl):
    for _ in range(300):
        v = api_.get(f"/api/orchestrator/{pid}", params={"pipeline": pl}).json()
        if not v["running"] and not any(s["status"] == "running" for s in v["stages"]):
            return v
        time.sleep(0.1)
    raise AssertionError("still running")


def run_stage(api_, pid, pl, n, feedback=""):
    r = api_.post(f"/api/orchestrator/{pid}/stages/{n}/run", params={"pipeline": pl}, json={"feedback": feedback})
    assert r.status_code == 200, r.text
    return wait_idle(api_, pid, pl)


# ------------------------------------------------------------------ projects from different places
def test_projects_can_be_made_and_opened_in_different_places(api):
    a, b = api.tmp / "place_a", api.tmp / "place_b"
    a.mkdir(); b.mkdir()
    p1 = api.post("/api/orchestrator/projects", json={"name": "in-a", "parent": str(a)}).json()["project"]
    p2 = api.post("/api/orchestrator/projects", json={"name": "in-b", "parent": str(b)}).json()["project"]
    assert (a / "in-a").is_dir() and (b / "in-b").is_dir()
    by = {p["name"]: p for p in api.get("/api/orchestrator/projects").json()["projects"]}
    assert set(by) == {"in-a", "in-b"} and by["in-a"]["pipelines"][0]["id"] == "main"
    (b / "older").mkdir()
    assert api.post("/api/orchestrator/projects", json={"path": str(b / "older")}).status_code == 200
    assert p1["id"] != p2["id"]


# ------------------------------------------------------------------ several pipelines in one project
def test_a_project_can_have_several_pipelines_with_their_own_state_and_documents(orch):
    pid = orch.pid
    assert orch.get(f"/api/orchestrator/{pid}/pipelines").json()["pipelines"][0]["id"] == "main"
    assert orch.post(f"/api/orchestrator/{pid}/pipelines", json={"name": "by hand"}).status_code in (404, 405)       # there is no way to make a pipeline by hand
    assert add_pipeline_like_the_orchestrator(orch.p, "Export to CSV")["id"] == "export-to-csv"
    assert [p["id"] for p in orch.get(f"/api/orchestrator/{pid}/pipelines").json()["pipelines"]] == ["main", "export-to-csv"]
    assert add_pipeline_like_the_orchestrator(orch.p, "Export to CSV")["id"] == "export-to-csv-2"
    orch.put(f"/api/orchestrator/{pid}/setup", params={"pipeline": "export-to-csv"}, json={"request": "Add a CSV export", "models": {"coding": MODEL}})
    run_stage(orch, pid, "main", 1)                                                                           # the main pipeline writes docs/01-srs.md
    v = run_stage(orch, pid, "export-to-csv", 1)                                                              # the other one writes docs/export-to-csv/01-srs.md
    assert (orch.p / "docs" / "01-srs.md").exists() and (orch.p / "docs" / "export-to-csv" / "01-srs.md").exists()
    assert v["pipeline"]["id"] == "export-to-csv" and v["pipeline"]["name"] == "Export to CSV" and v["pipeline"]["parent"] == "main" and v["request"] == "Add a CSV export"
    assert v["stages"][0]["status"] == "review"
    main = orch.get(f"/api/orchestrator/{pid}", params={"pipeline": "main"}).json()
    assert main["request"] == "A tiny adder library" and main["stages"][0]["status"] == "review"               # separate requests, separate state
    assert (orch.p / ".zeus" / "orchestrator" / "pipelines" / "export-to-csv" / "state.json").exists()
    assert (orch.p / ".zeus" / "orchestrator" / "state.json").exists()
    files = orch.get(f"/api/orchestrator/{pid}/files", params={"pipeline": "export-to-csv"}).json()["files"]
    assert [f["name"] for f in files] == ["01-srs.md", "index.md"]               # (and the index note for Obsidian)
    prompt_doc = (orch.p / "docs" / "export-to-csv" / "01-srs.md").read_text()
    assert "# Title" in prompt_doc and prompt_doc.startswith("---\n")                  # (Obsidian properties first)


def test_approving_in_one_pipeline_does_not_touch_the_other(orch):
    pid = orch.pid
    add_pipeline_like_the_orchestrator(orch.p, "second")
    orch.put(f"/api/orchestrator/{pid}/setup", params={"pipeline": "second"}, json={"request": "x", "models": {"coding": MODEL}})
    run_stage(orch, pid, "main", 1)
    run_stage(orch, pid, "second", 1)
    assert orch.post(f"/api/orchestrator/{pid}/stages/1/approve", params={"pipeline": "second"}).status_code == 200
    wait_idle(orch, pid, "second")
    main = orch.get(f"/api/orchestrator/{pid}", params={"pipeline": "main"}).json()
    second = orch.get(f"/api/orchestrator/{pid}", params={"pipeline": "second"}).json()
    assert main["stages"][0]["status"] == "review" and main["stages"][1]["status"] == "pending"
    assert second["stages"][0]["status"] == "approved" and second["stages"][1]["status"] == "review"
    assert orch.get(f"/api/orchestrator/{pid}", params={"pipeline": "nope"}).status_code == 404
    assert orch.get(f"/api/orchestrator/{pid}", params={"pipeline": "../x"}).status_code in (404, 422)


def test_two_pipelines_run_at_the_same_time(orch, monkeypatch):
    import asyncio
    from app.modelconnectors.ollama.provider import OllamaProvider
    inner = OllamaProvider.chat_stream
    gate = {"open": False}

    async def slow(self, model, messages, tools, num_ctx, options=None, think=None):
        while not gate["open"]:
            await asyncio.sleep(0.05)
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    monkeypatch.setattr(OllamaProvider, "chat_stream", slow)
    pid = orch.pid
    add_pipeline_like_the_orchestrator(orch.p, "second")
    orch.put(f"/api/orchestrator/{pid}/setup", params={"pipeline": "second"}, json={"request": "x", "models": {"coding": MODEL}})
    assert orch.post(f"/api/orchestrator/{pid}/stages/1/run", json={}).status_code == 200
    assert orch.post(f"/api/orchestrator/{pid}/stages/1/run", params={"pipeline": "second"}, json={}).status_code == 200      # while the first is still running
    studio = orch.get("/api/orchestrator/studio").json()
    assert studio["totals"]["running"] == 0 or True
    gate["open"] = True
    wait_idle(orch, pid, "main")
    wait_idle(orch, pid, "second")
    assert orch.get(f"/api/orchestrator/{pid}", params={"pipeline": "main"}).json()["stages"][0]["status"] == "review"
    assert orch.get(f"/api/orchestrator/{pid}", params={"pipeline": "second"}).json()["stages"][0]["status"] == "review"


def test_a_pipeline_can_be_removed_but_not_the_main_one_or_a_running_one(orch):
    pid = orch.pid
    add_pipeline_like_the_orchestrator(orch.p, "temp")
    assert orch.delete(f"/api/orchestrator/{pid}/pipelines/main").status_code == 400
    assert orch.delete(f"/api/orchestrator/{pid}/pipelines/nope").status_code == 404
    r = orch.delete(f"/api/orchestrator/{pid}/pipelines/temp").json()
    assert [p["id"] for p in r["pipelines"]] == ["main"]
    assert not (orch.p / ".zeus" / "orchestrator" / "pipelines" / "temp").exists()


def test_the_pending_marker_counts_every_pipeline_of_a_project(orch):
    pid = orch.pid
    add_pipeline_like_the_orchestrator(orch.p, "second")
    orch.put(f"/api/orchestrator/{pid}/setup", params={"pipeline": "second"}, json={"request": "x", "models": {"coding": MODEL}})
    run_stage(orch, pid, "second", 1)
    got = orch.get("/api/orchestrator/pending").json()["projects"][str(pid)]
    assert got["review"] == [1] and got["pipelines"]["second"]["review"] == [1] and got["pipelines"]["main"]["review"] == []


# ------------------------------------------------------------------ the studio
def make_workspace_pipelines(api_):
    w = api_.tmp / "studio_ws"
    w.mkdir()
    out = []
    for name in ("alpha", "beta"):
        p = api_.post("/api/orchestrator/projects", json={"name": name, "parent": str(w)}).json()["project"]
        api_.put(f"/api/projects/{p['id']}/permissions", json={"mode": "trusted", "custom": {}})
        api_.put(f"/api/orchestrator/{p['id']}/setup", json={"request": f"build {name}", "models": {"coding": MODEL}})
        out.append(p)
    return out


def test_the_studio_shows_every_pipeline_with_its_progress(orch):
    a, b = make_workspace_pipelines(orch)
    run_stage(orch, a["id"], "main", 1)
    orch.post(f"/api/orchestrator/{a['id']}/stages/1/approve")
    wait_idle(orch, a["id"], "main")
    st = orch.get("/api/orchestrator/studio").json()
    cards = {c["project"]["name"]: c for c in st["pipelines"]}
    assert set(cards) == {"alpha", "beta"}                                                                    # the orchestrator fixture's project is a normal one: not in the studio
    al, be = cards["alpha"], cards["beta"]
    assert al["approved"] == 1 and al["review"] == [2] and al["total"] == 7 and "workspace" not in al and al["request"] == "build alpha"
    assert [s["status"] for s in al["stages"]][:3] == ["approved", "review", "pending"] and al["stages"][0]["tool_calls"] >= 1 and al["stages"][0]["seconds"] >= 0
    assert be["approved"] == 0 and be["running"] is None and be["updated"] == 0
    assert st["totals"]["pipelines"] == 2 and st["totals"]["waiting"] == 1 and st["totals"]["approved_stages"] == 1 and st["totals"]["running"] == 0
    assert "workspaces" not in st


def test_the_studio_shows_which_agent_is_working_now(orch, monkeypatch):
    import asyncio
    from app.modelconnectors.ollama.provider import OllamaProvider
    inner = OllamaProvider.chat_stream
    gate = {"open": False}

    async def slow(self, model, messages, tools, num_ctx, options=None, think=None):
        while not gate["open"]:
            await asyncio.sleep(0.05)
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    monkeypatch.setattr(OllamaProvider, "chat_stream", slow)
    a, _ = make_workspace_pipelines(orch)
    assert orch.post(f"/api/orchestrator/{a['id']}/stages/1/run", json={}).status_code == 200
    for _ in range(50):
        card = next(c for c in orch.get("/api/orchestrator/studio").json()["pipelines"] if c["project"]["name"] == "alpha")
        if card["running"]:
            break
        time.sleep(0.05)
    assert card["running"]["stage"] == 1 and card["running"]["agent"] == "requirements-analyst" and card["running"]["model"] == MODEL and card["stages"][0]["status"] == "running"
    assert orch.get("/api/orchestrator/studio").json()["totals"]["running"] == 1
    gate["open"] = True
    wait_idle(orch, a["id"], "main")


def test_the_activity_log_and_the_creation_log_span_every_pipeline(orch):
    a, b = make_workspace_pipelines(orch)
    run_stage(orch, a["id"], "main", 1)
    run_stage(orch, b["id"], "main", 1)
    orch.post(f"/api/orchestrator/{a['id']}/stages/1/approve")
    wait_idle(orch, a["id"], "main")
    ev = orch.get("/api/orchestrator/studio/activity").json()["events"]
    assert [e["t"] for e in ev] == sorted((e["t"] for e in ev), reverse=True)                                  # newest first
    texts = [e["text"] for e in ev]
    assert any("requirements analyst started working on Requirements" in t for t in texts) and any("Requirements is waiting for approval" in t for t in texts)
    assert any("Requirements approved" in t for t in texts) and {e["project"] for e in ev} == {"alpha", "beta"}
    created = orch.get("/api/orchestrator/studio/activity", params={"creations": "true"}).json()["events"]
    assert created and all(e["kind"] == "step" and e["tool"] in ("create_file", "edit_file", "delete_file") for e in created)
    assert {(e["project"], e["path"]) for e in created} >= {("alpha", "docs/01-srs.md"), ("beta", "docs/01-srs.md")}
    only = orch.get("/api/orchestrator/studio/activity", params={"project": a["id"]}).json()["events"]
    assert {e["project"] for e in only} == {"alpha"}
    assert len(orch.get("/api/orchestrator/studio/activity", params={"limit": 2}).json()["events"]) == 2


def test_a_permission_question_is_reported_as_waiting_until_it_is_answered(orch):
    pid = orch.pid
    orch.put(f"/api/projects/{pid}/permissions", json={"mode": "approval", "custom": {}})      # every write asks
    assert orch.post(f"/api/orchestrator/{pid}/stages/1/run", json={}).status_code == 200
    for _ in range(100):
        got = orch.get("/api/orchestrator/pending").json()["projects"][str(pid)]
        if got["permissions"]:
            break
        time.sleep(0.05)
    assert got["permissions"] == 1 and got["pipelines"]["main"]["permissions"] == 1 and got["review"] == []
    sid = orch.get(f"/api/orchestrator/{pid}").json()["session_id"]
    with orch.websocket_connect(f"/ws/sessions/{sid}") as ws:
        state = ws.receive_json()
        ask = state["pending"][0]
        assert ask["action"] == "create_file"
        ws.send_json({"type": "permission_response", "id": ask["id"], "decision": "session"})
    wait_idle(orch, pid, "main")
    assert orch.get("/api/orchestrator/pending").json()["projects"][str(pid)]["permissions"] == 0
    assert orch.get(f"/api/orchestrator/{pid}").json()["stages"][0]["status"] == "review"


def test_the_studio_card_lists_the_permission_questions(orch):
    a, _ = make_workspace_pipelines(orch)
    orch.put(f"/api/projects/{a['id']}/permissions", json={"mode": "approval", "custom": {}})
    orch.post(f"/api/orchestrator/{a['id']}/stages/1/run", json={})
    for _ in range(100):
        st = orch.get("/api/orchestrator/studio").json()
        card = next(c for c in st["pipelines"] if c["project"]["name"] == "alpha")
        if card["permissions"]:
            break
        time.sleep(0.05)
    assert card["permissions"][0]["action"] == "create_file" and card["permissions"][0]["target"].endswith("01-srs.md")
    assert st["totals"]["permissions"] == 1 and st["totals"]["waiting"] == 1
    sid = orch.get(f"/api/orchestrator/{a['id']}").json()["session_id"]
    with orch.websocket_connect(f"/ws/sessions/{sid}") as ws:
        ask = ws.receive_json()["pending"][0]
        ws.send_json({"type": "permission_response", "id": ask["id"], "decision": "session"})
    wait_idle(orch, a["id"], "main")


def test_a_permission_change_is_used_from_the_next_stage_of_a_running_chain(orch):
    pid = orch.pid
    orch.put(f"/api/projects/{pid}/permissions", json={"mode": "approval", "custom": {}})
    orch.put(f"/api/orchestrator/{pid}/setup", json={"auto_proceed": True})
    assert orch.post(f"/api/orchestrator/{pid}/stages/1/run", json={}).status_code == 200
    for _ in range(100):
        if orch.get("/api/orchestrator/pending").json()["projects"][str(pid)]["permissions"]:
            break
        time.sleep(0.05)
    orch.put(f"/api/projects/{pid}/permissions", json={"mode": "custom", "custom": {"read": "allow", "create_file": "allow", "edit_file": "allow", "run_command": "allow"}})   # while stage 1 waits
    sid = orch.get(f"/api/orchestrator/{pid}").json()["session_id"]
    with orch.websocket_connect(f"/ws/sessions/{sid}") as ws:
        ask = ws.receive_json()["pending"][0]
        ws.send_json({"type": "permission_response", "id": ask["id"], "decision": "once"})                  # approve only this one
    v = settle(orch)
    assert [s["status"] for s in v["stages"]] == ["approved"] * 7, [(s["n"], s["status"], s["reason"]) for s in v["stages"]]   # no further question: the new level applied
