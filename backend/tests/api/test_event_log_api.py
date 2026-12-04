"""The event log through the real app: a chat run is recorded with the numbers the window receives; the Orchestrator's conversation has its own log in its folder; deleting the conversation deletes its log."""
import json

from ..orchestrator.test_orchestrator import orch, run  # noqa: F401
from .scripted_ollama import MODEL, api, project, run_prompt  # noqa: F401


def log_of(api, p, uid, scope="chat"):
    return p / ".zeus" / scope / "events" / f"{uid}.jsonl"


def events(path):
    return [json.loads(x) for x in path.read_text().splitlines()]


def test_a_chat_run_is_recorded_and_the_window_gets_the_same_numbers(api):
    p = project(api)
    api.put(f"/api/projects/{p['id']}/permissions", json={"mode": "trusted"})
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    sent = run_prompt(api, s["id"], "TOOL please")
    path = log_of(api, api.tmp / "proj", s["uid"])
    ev = events(path)
    names = [e["name"] for e in ev]
    assert names[0] == "run.start" and names[-1] == "run.end" and "model.request" in names and "tool.start" in names and "tool.result" in names and "file.changed" in names
    assert [e["seq"] for e in ev] == list(range(1, len(ev) + 1))                                              # gap-free
    stored = {e["seq"]: e["type"] for e in ev}
    assert all(stored.get(m["seq"]) == m["type"] for m in sent if "seq" in m)                                # the window's seq is the log's seq, event for event
    assert not any(e["name"] == "model.token" for e in ev) and any(m["type"] == "token" for m in sent)       # tokens are shown, not stored
    req = next(e for e in ev if e["name"] == "model.request")
    assert req["data"]["model"] == MODEL and req["data"]["messages"] >= 2 and len(req["data"]["prompt_sha256"]) == 64 and "prompt" not in req["data"]


def test_trace_mode_keeps_the_whole_prompt(api):
    p = project(api)
    api.app.state.ctx.db.set_setting("event_trace", "on")
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    run_prompt(api, s["id"], "hello there")
    req = next(e for e in events(log_of(api, api.tmp / "proj", s["uid"])) if e["name"] == "model.request")
    assert "hello there" in json.dumps(req["data"]["prompt"])


def test_the_log_can_be_turned_off(api):
    p = project(api)
    api.app.state.ctx.db.set_setting("event_log", "off")
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    sent = run_prompt(api, s["id"], "hello")
    assert not log_of(api, api.tmp / "proj", s["uid"]).exists() and any(m["type"] == "run_end" for m in sent)


def test_deleting_a_conversation_deletes_its_log(api):
    p = project(api)
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    run_prompt(api, s["id"], "hello")
    path = log_of(api, api.tmp / "proj", s["uid"])
    assert path.is_file()
    assert api.delete(f"/api/sessions/{s['id']}").status_code == 200
    assert not path.exists()


def test_the_orchestrators_conversation_logs_in_its_own_folder(orch):
    run(orch, 1)
    state = json.loads((orch.p / ".zeus" / "orchestrator" / "state.json").read_text())
    uid = state["session_uid"]
    path = log_of(orch, orch.p, uid, "orchestrator")
    ev = events(path)
    assert any(e["name"] == "stage.start" or e["name"] == "tool.start" for e in ev) and ev[-1]["name"] in ("run.end", "orchestrator", "notice", "model.usage", "stage.start")
    assert [e["seq"] for e in ev] == list(range(1, len(ev) + 1))


def test_the_events_route_pages_filters_and_tails(api):
    p = project(api)
    api.put(f"/api/projects/{p['id']}/permissions", json={"mode": "trusted"})
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    run_prompt(api, s["id"], "TOOL please")
    total = len(events(log_of(api, api.tmp / "proj", s["uid"])))
    whole = api.get(f"/api/sessions/{s['id']}/events").json()
    assert whole["last_seq"] == total and [e["seq"] for e in whole["events"]] == list(range(1, total + 1))
    page = api.get(f"/api/sessions/{s['id']}/events", params={"after": 3, "limit": 2}).json()
    assert [e["seq"] for e in page["events"]] == [4, 5] and page["last_seq"] == total
    tools = api.get(f"/api/sessions/{s['id']}/events", params={"names": "tool.*,run.end"}).json()["events"]
    assert tools and all(e["name"].startswith("tool.") or e["name"] == "run.end" for e in tools)
    assert [e["seq"] for e in api.get(f"/api/sessions/{s['id']}/events", params={"tail": True, "limit": 3}).json()["events"]] == [total - 2, total - 1, total]
    assert api.get("/api/sessions/9999/events").status_code == 404


def test_the_orchestrator_events_route_finds_the_pipelines_log(orch):
    assert orch.get(f"/api/orchestrator/{orch.pid}/events").json() == {"events": [], "last_seq": 0, "dropped": 0}
    run(orch, 1)
    got = orch.get(f"/api/orchestrator/{orch.pid}/events", params={"names": "stage.*,run.*"}).json()
    assert got["last_seq"] > 0 and any(e["name"] == "stage.start" for e in got["events"]) and all(e["name"].split(".")[0] in ("stage", "run") for e in got["events"])


def test_the_process_route_summarises_the_models_per_phase(orch):
    assert orch.get(f"/api/orchestrator/{orch.pid}/process").json() == {"stages": []}
    run(orch, 1)
    s = orch.get(f"/api/orchestrator/{orch.pid}/process").json()
    assert s["stages"][0]["n"] == 1 and s["stages"][0]["requests"] >= 1 and s["stages"][0]["models"]


def test_the_process_route_includes_fix_rounds(orch):
    run(orch, 1)
    sid = orch.app.state.ctx.sessions.get  # noqa: F841 (the route reads the same log the pipeline wrote)
    from app.workspace import eventlog
    path = orch.app.state.ctx.event_file(orch.get(f"/api/orchestrator/{orch.pid}").json()["session_id"])
    log = eventlog.EventLog("x", lambda: path)
    log.stamp({"type": "stage_start", "stage": 5})
    log.stamp({"type": "fix_round", "stage": 5, "round": 2, "max": 5, "reason": "does not compile", "model": "m"})
    s = orch.get(f"/api/orchestrator/{orch.pid}/process").json()
    five = next(x for x in s["stages"] if x["n"] == 5)
    assert five["fix_rounds"] == 2 and five["fix_max"] == 5
