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
