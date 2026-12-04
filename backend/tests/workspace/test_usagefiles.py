"""The token usage survives the loss of the database: every model call is also written to <project>/.zeus/usage/<uid>.jsonl, and the two are made to agree at start-up and on restore."""
import json
import threading
import uuid

import pytest
from fastapi.testclient import TestClient

from app.agents.usagelog import UsageLog
from app.api.main import create_app
from app.maintenance import reset
from app.workspace import layout, usagefiles as uf


def make(tmp_path, name="a.db"):
    app = create_app(str(tmp_path / name))
    return TestClient(app), app


@pytest.fixture
def proj(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    return d


def conversation(client, app, proj):
    p = client.post("/api/projects", json={"path": str(proj)}).json()
    uid = uuid.uuid4().hex
    sid = app.state.db.x("INSERT INTO sessions(project_id,title,model,num_ctx,created,updated,input_tokens,output_tokens,uid) VALUES(?,?,?,?,?,?,?,?,?)", (p["id"], "Long chat", "m1", 8192, 1.0, 2.0, 0, 0, uid))
    return sid, uid


def call(log, sid, n=1, prompt=1000, comp=200):
    for i in range(n):
        log.record(sid, model="m1", usage={"prompt_eval_count": prompt + i, "eval_count": comp, "eval_duration": 2_000_000_000}, started=0.0, first=0.3, ended=2.5, ctx=8192, tool_calls=1)


def lines(proj, uid):
    return [json.loads(l) for l in (proj / ".zeus" / "chat" / "usage" / f"{uid}.jsonl").read_text().splitlines()]


def test_every_call_is_written_to_the_project_folder_as_it_is_recorded(tmp_path, proj):
    client, app = make(tmp_path)
    sid, uid = conversation(client, app, proj)
    call(UsageLog(app.state.db), sid, 3)
    rows = lines(proj, uid)
    assert len(rows) == 3 and rows[0]["prompt_tokens"] == 1000 and rows[2]["prompt_tokens"] == 1002 and rows[0]["model"] == "m1" and rows[0]["tokens_per_sec"] == 100.0
    assert set(rows[0]) == set(uf.COLUMNS) and (proj / ".zeus" / ".gitignore").read_text().strip() == "*"                  # (never committed by accident)
    assert len(app.state.db.q("SELECT 1 FROM turns")) == 3


def test_the_graphs_come_back_after_the_database_is_lost(tmp_path, proj):
    client, app = make(tmp_path, "first.db")
    sid, uid = conversation(client, app, proj)
    call(UsageLog(app.state.db), sid, 40)
    app.state.db.x("UPDATE sessions SET input_tokens=40200, output_tokens=8000 WHERE id=?", (sid,))
    app.state.zfiles.write_session(sid)
    before = UsageLog(app.state.db).session(sid)
    client2, app2 = make(tmp_path, "brand-new.db")                                          # the database is gone; .zeus is not
    pid2 = client2.post("/api/projects", json={"path": str(proj)}).json()["id"]               # (the folder is opened again)
    s2 = client2.get("/api/sessions", params={"project_id": pid2}).json()[0]
    after = UsageLog(app2.state.db).session(s2["id"])
    assert after["summary"]["turns"] == 40 and after["summary"]["recorded_input"] == before["summary"]["recorded_input"] and len(after["turns"]) == 40
    assert after["summary"]["partial"] is False and after["session"]["input_tokens"] == 40200
    assert [t["prompt_tokens"] for t in after["turns"]] == [t["prompt_tokens"] for t in before["turns"]]


def test_calls_only_the_database_has_are_saved_to_the_file_and_the_file_is_not_emptied(tmp_path, proj):
    client, app = make(tmp_path)
    sid, uid = conversation(client, app, proj)
    for i in range(5):                                                                       # recorded before this protection existed: only in the database
        app.state.db.x("INSERT INTO turns(session_id,created,model,prompt_tokens,completion_tokens,total_ms) VALUES(?,?,?,?,?,?)", (sid, 100.0 + i, "old", 10 + i, 5, 1000))
    assert not (proj / ".zeus" / "chat" / "usage" / f"{uid}.jsonl").exists()
    out = uf.reconcile(app.state.db, sid)
    assert out == {"loaded": 0, "saved": 5} and [r["prompt_tokens"] for r in lines(proj, uid)] == [10, 11, 12, 13, 14]
    assert uf.reconcile(app.state.db, sid) == {"loaded": 0, "saved": 0}                       # nothing more to do
    app.state.db.x("DELETE FROM turns WHERE session_id=?", (sid,))                            # the table is emptied (a lost database, a bug): the file brings it back
    assert uf.reconcile(app.state.db, sid) == {"loaded": 5, "saved": 0} and len(app.state.db.q("SELECT 1 FROM turns")) == 5
    assert len(lines(proj, uid)) == 5                                                        # and the file was not touched


def test_both_sides_with_different_calls_end_with_all_of_them_and_the_old_file_is_kept(tmp_path, proj):
    client, app = make(tmp_path)
    sid, uid = conversation(client, app, proj)
    call(UsageLog(app.state.db), sid, 2)
    app.state.db.x("INSERT INTO turns(session_id,created,model,prompt_tokens,completion_tokens,total_ms) VALUES(?,?,?,?,?,?)", (sid, 5.0, "only-db", 7, 7, 700))
    uf.append(uf.where(app.state.db, sid), {"created": 9e9, "model": "only-file", "prompt_tokens": 8, "completion_tokens": 8, "total_ms": 800})
    out = uf.reconcile(app.state.db, sid)
    assert out == {"loaded": 1, "saved": 1}
    assert {t["model"] for t in lines(proj, uid)} == {"m1", "only-db", "only-file"} and len(app.state.db.q("SELECT 1 FROM turns")) == 4
    assert (proj / ".zeus" / "chat" / "usage" / f"{uid}.jsonl.bak").is_file()                          # the file it replaced stays beside it


def test_a_damaged_file_is_read_as_far_as_it_goes_and_bad_input_is_refused(tmp_path, proj):
    client, app = make(tmp_path)
    sid, uid = conversation(client, app, proj)
    call(UsageLog(app.state.db), sid, 3)
    f = proj / ".zeus" / "chat" / "usage" / f"{uid}.jsonl"
    f.write_text(f.read_text() + "not json at all\n" + '{"created": "x"}\n' + '{"created": 7, "prompt_tokens": true, "model": 5}\n' + '{"created": 8, "prompt_tok')           # junk and a cut-off last line
    got = uf.read(uf.where(app.state.db, sid))
    assert len(got) == 4 and got[-1]["prompt_tokens"] == 0 and got[-1]["model"] is None                                  # (booleans and wrong types do not become numbers)
    assert layout.valid_uid("../../etc/passwd") is False and layout.valid_uid("x" * 32) is False
    gone = {"file": proj.parent / "missing" / ".zeus" / "chat" / "usage" / f"{uid}.jsonl", "root": proj.parent / "missing"}
    assert uf.append(gone, {"created": 1.0}) is False and not (proj.parent / "missing").exists()                  # a folder that is gone is not made again
    link = proj / ".zeus" / "chat" / "usage" / ("a" * 32 + ".jsonl")
    link.symlink_to("/etc/hostname")
    assert uf.read({"file": link, "root": proj}) == []                                         # a link is never followed


def test_many_calls_at_once_do_not_interleave(tmp_path, proj):
    client, app = make(tmp_path)
    sid, uid = conversation(client, app, proj)
    ts = [threading.Thread(target=call, args=(UsageLog(app.state.db), sid, 25)) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(lines(proj, uid)) == 200 and len(uf.read(uf.where(app.state.db, sid))) == 200


def test_removing_a_conversation_removes_its_usage_file_and_a_reset_clears_the_folder(tmp_path, proj):
    client, app = make(tmp_path)
    sid, uid = conversation(client, app, proj)
    call(UsageLog(app.state.db), sid, 2)
    f = proj / ".zeus" / "chat" / "usage" / f"{uid}.jsonl"
    assert f in reset.project_files(str(proj))                                                # the reset lists it (and so shows it in the preview)
    app.state.zfiles.remove_session(sid)
    assert not f.exists()
    sid2, uid2 = conversation(client, app, proj)
    call(UsageLog(app.state.db), sid2, 1)
    f2 = proj / ".zeus" / "chat" / "usage" / f"{uid2}.jsonl"
    assert f2.is_file()
    reset.run(app.state.db, str(tmp_path / "a.db"), ["project_data"], tmp_path / "home", tmp_path / "data", [str(proj)])
    assert not f2.exists() and not (proj / ".zeus").exists()                                  # a reset leaves nothing of it behind (it is the user's own choice to start over)
