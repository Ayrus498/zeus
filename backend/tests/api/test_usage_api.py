"""/api/usage/*: what the Token usage window polls."""
from app.agents.usagelog import UsageLog


def make_session(client, tmp_path, name="proj"):
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    p = client.post("/api/projects", json={"path": str(d)}).json()
    s = client.post("/api/sessions", json={"project_id": p["id"], "model": "m"}).json()
    return p, s


def test_the_picker_and_the_session_view(client, tmp_path):
    _, s = make_session(client, tmp_path)
    db = client.app.state.db
    UsageLog(db).record(s["id"], model="m", usage={"prompt_eval_count": 50, "eval_count": 5, "eval_duration": 500_000_000}, started=0.0, first=0.3, ended=1.1, ctx=4096)
    lst = client.get("/api/usage/sessions").json()
    assert [r["id"] for r in lst["sessions"]] == [s["id"]] and lst["sessions"][0]["turns"] == 1 and lst["sessions"][0]["project"] == "proj"
    d = client.get(f"/api/usage/sessions/{s['id']}").json()
    assert d["session"]["id"] == s["id"] and d["summary"]["turns"] == 1 and d["turns"][0]["first_token_ms"] == 300 and d["turns"][0]["tokens_per_sec"] == 10.0


def test_an_unchanged_answer_is_not_sent_again(client, tmp_path):
    _, s = make_session(client, tmp_path)
    v = client.get(f"/api/usage/sessions/{s['id']}").json()["version"]
    assert client.get(f"/api/usage/sessions/{s['id']}", params={"since": v}).json() == {"version": v, "unchanged": True}
    UsageLog(client.app.state.db).record(s["id"], model="m", usage={"prompt_eval_count": 1, "eval_count": 1}, started=0, first=0.1, ended=0.2)
    again = client.get(f"/api/usage/sessions/{s['id']}", params={"since": v}).json()
    assert "unchanged" not in again and again["summary"]["turns"] == 1
    lv = client.get("/api/usage/sessions").json()["version"]
    assert client.get("/api/usage/sessions", params={"since": lv}).json() == {"version": lv, "unchanged": True}


def test_unknown_conversation_is_404(client):
    assert client.get("/api/usage/sessions/99999").status_code == 404


def test_the_limit_is_bounded(client, tmp_path):
    make_session(client, tmp_path)
    assert client.get("/api/usage/sessions", params={"limit": 0}).status_code == 200
    assert client.get("/api/usage/sessions", params={"limit": 10**9}).status_code == 200


# ------------------------------------------------------------------ export (the window's Import loads it again)
def local(client):
    from fastapi.testclient import TestClient
    return TestClient(client.app, base_url="http://127.0.0.1:8765")


def test_export_one_conversation_or_all_as_a_downloadable_json_document(client, tmp_path):
    p, s = make_session(client, tmp_path)
    _, s2 = make_session(client, tmp_path, "other")
    UsageLog(client.app.state.db).record(s["id"], model="m", usage={"prompt_eval_count": 50, "eval_count": 5, "eval_duration": 500_000_000}, started=0.0, first=0.3, ended=1.1, ctx=4096, tool_calls=2)
    c = local(client)
    r = c.get(f"/api/usage/export?session={s['id']}")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and f"session-{s['id']}.json" in r.headers["content-disposition"]
    doc = r.json()
    assert doc["format"] == "zeus-usage" and doc["version"] == 1 and doc["scope"] == "session" and len(doc["sessions"]) == 1
    sess = doc["sessions"][0]
    assert sess["id"] == s["id"] and sess["project"] == "proj" and sess["has_folder"] is True and "project_path" not in sess and str(tmp_path) not in r.text
    assert sess["turns"] == [{"created": sess["turns"][0]["created"], "model": "m", "ctx": 4096, "prompt_tokens": 50, "completion_tokens": 5, "first_token_ms": 300, "total_ms": 1100,
                              "load_ms": None, "prompt_eval_ms": None, "eval_ms": 500, "tokens_per_sec": 10.0, "tool_calls": 2}]
    everything = c.get("/api/usage/export").json()
    assert everything["scope"] == "all" and {x["id"] for x in everything["sessions"]} == {s["id"], s2["id"]}
    assert c.get("/api/usage/export?session=99999").status_code == 404


def test_export_names_no_folder_for_a_chat_without_one_and_is_local_only(client):
    chat = client.post("/api/sessions", json={"project_id": None, "model": "m"}).json()
    c = local(client)
    sess = c.get(f"/api/usage/export?session={chat['id']}").json()["sessions"][0]
    assert sess["project"] is None and sess["has_folder"] is False
    assert c.get("/api/usage/export", headers={"origin": "https://evil.example"}).status_code == 403
