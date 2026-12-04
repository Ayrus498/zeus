"""What the Token usage window reads: one row per model call (tokens, first-token latency, total time, speed), summaries per conversation, and the picker's totals."""
import asyncio

import pytest

from app.agents.engine import AgentEngine
from app.agents.usagelog import KEEP, UsageLog
from app.toolchain.engine import ToolEngine
from app.workspace.projects import ProjectManager
from app.workspace.sessions import SessionManager


@pytest.fixture
def world(db, tmp_path):
    d = tmp_path / "proj"
    d.mkdir()
    proj = ProjectManager(db).add(str(d))
    sm = SessionManager(db)
    return db, UsageLog(db), sm, proj, sm.create(proj["id"], title="first", model="m1")


def call(log, sid, *, prompt=100, comp=20, started=10.0, first=10.4, ended=12.0, **usage):
    log.record(sid, model="m1", usage={"prompt_eval_count": prompt, "eval_count": comp, **usage}, started=started, first=first, ended=ended, ctx=8192, tool_calls=1)


def test_a_call_is_stored_with_the_engines_own_durations(world):
    db, log, _, _, s = world
    call(log, s["id"], load_duration=2_000_000_000, prompt_eval_duration=300_000_000, eval_duration=1_000_000_000)
    t = db.one("SELECT * FROM turns")
    assert (t["prompt_tokens"], t["completion_tokens"], t["ctx"], t["tool_calls"], t["model"]) == (100, 20, 8192, 1, "m1")
    assert (t["first_token_ms"], t["total_ms"]) == (400, 2000)                                    # measured: first chunk after 0.4 s, answer complete after 2.0 s
    assert (t["load_ms"], t["prompt_eval_ms"], t["eval_ms"]) == (2000, 300, 1000)                  # reported by the engine
    assert t["tokens_per_sec"] == 20.0                                                            # 20 tokens in 1 s of generation


def test_without_generation_time_the_speed_is_measured_from_the_first_chunk(world):
    db, log, _, _, s = world
    call(log, s["id"], comp=32, started=0.0, first=0.5, ended=2.5)                                 # an engine that gives no durations
    t = db.one("SELECT * FROM turns")
    assert t["tokens_per_sec"] == 16.0 and t["load_ms"] is None and t["eval_ms"] is None


def test_what_cannot_be_known_is_left_empty_not_invented(world):
    db, log, _, _, s = world
    log.record(s["id"], model="m1", usage={}, started=1.0, first=None, ended=1.2)
    t = db.one("SELECT * FROM turns")
    assert (t["first_token_ms"], t["tokens_per_sec"], t["prompt_tokens"], t["completion_tokens"]) == (None, None, 0, 0) and t["total_ms"] == 200


def test_a_problem_while_recording_never_reaches_the_conversation(world):
    _, log, _, _, _ = world
    log.record(99999, model="m", usage={"prompt_eval_count": 1}, started=0, first=0, ended=1)        # no such conversation (foreign key)
    log.record(1, model="m", usage=None, started=0, first=0, ended=1)                                 # nonsense input


def test_the_session_view_summarises_latency_and_speed(world):
    _, log, _, _, s = world
    for i, (first, total) in enumerate([(0.2, 1.0), (0.4, 2.0), (0.6, 3.0), (2.0, 9.0)]):
        call(log, s["id"], prompt=100 + i, comp=10, started=0.0, first=first, ended=total, eval_duration=1_000_000_000)
    d = log.session(s["id"])
    sm = d["summary"]
    assert sm["turns"] == 4 and sm["recorded_input"] == 406 and sm["recorded_output"] == 40 and sm["busy_ms"] == 15000
    assert sm["first_token_ms"] == {"avg": 800.0, "median": 500.0, "p95": 2000, "max": 2000}
    assert sm["total_ms"]["max"] == 9000 and sm["total_ms"]["median"] == 2500.0 and sm["tokens_per_sec"] == {"avg": 10.0, "max": 10.0}
    assert [t["prompt_tokens"] for t in d["turns"]] == [100, 101, 102, 103] and d["truncated"] is False


def test_tokens_counted_before_details_were_kept_are_flagged_as_partial(world):
    db, log, _, _, s = world
    db.x("UPDATE sessions SET input_tokens=500, output_tokens=50 WHERE id=?", (s["id"],))           # an older conversation: totals only
    d = log.session(s["id"])
    assert d["summary"]["turns"] == 0 and d["summary"]["partial"] is True and d["turns"] == [] and d["summary"]["first_token_ms"]["avg"] is None
    call(log, s["id"], prompt=500, comp=50)
    assert log.session(s["id"])["summary"]["partial"] is False


def test_a_long_conversation_sends_only_the_last_calls_but_summarises_all(world):
    db, log, _, _, s = world
    db.conn().__enter__().executemany("INSERT INTO turns(session_id,created,total_ms,completion_tokens) VALUES(?,?,?,?)", [(s["id"], float(i), 1000, 1) for i in range(KEEP + 25)])
    d = log.session(s["id"])
    assert len(d["turns"]) == KEEP and d["truncated"] is True and d["summary"]["turns"] == KEEP + 25
    assert d["turns"][-1]["id"] > d["turns"][0]["id"]                                              # oldest first, the newest are kept


def test_the_version_changes_with_every_call_so_the_window_can_skip_unchanged_answers(world):
    _, log, _, _, s = world
    v0 = log.session(s["id"])["version"]
    assert log.session(s["id"])["version"] == v0
    call(log, s["id"])
    assert log.session(s["id"])["version"] != v0


def test_the_picker_lists_every_conversation_with_its_totals(world, tmp_path):
    db, log, sm, proj, s = world
    other = sm.create(proj["id"], title="second", model="m")
    chat = sm.create(ProjectManager(db).scratch()["id"], title="no folder", model="m")
    db.x("UPDATE sessions SET input_tokens=10, output_tokens=5 WHERE id=?", (s["id"],))
    db.x("UPDATE sessions SET input_tokens=1, output_tokens=2, updated=updated+100 WHERE id=?", (other["id"],))
    call(log, s["id"])
    d = log.sessions()
    by = {r["id"]: r for r in d["sessions"]}
    assert d["sessions"][0]["id"] == other["id"]                                                  # newest first
    assert by[s["id"]]["turns"] == 1 and by[other["id"]]["turns"] == 0 and by[s["id"]]["project"] == "proj" and by[s["id"]]["has_folder"] is True
    assert by[chat["id"]]["has_folder"] is False and by[chat["id"]]["project"] is None
    assert d["totals"] == {"input_tokens": 11, "output_tokens": 7, "sessions": 3}
    assert log.sessions()["version"] == d["version"]


def test_unknown_conversation_gives_none(world):
    assert world[1].session(424242) is None


def test_deleting_a_conversation_deletes_its_calls(world):
    db, log, sm, _, s = world
    call(log, s["id"])
    sm.delete(s["id"])
    assert db.one("SELECT COUNT(*) n FROM turns")["n"] == 0


class Scripted:
    def __init__(self, delay=0.0):
        self.delay = delay

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        await asyncio.sleep(self.delay)                                                            # the model takes a while before the first token
        yield {"message": {"content": "hi"}}
        await asyncio.sleep(0.05)
        yield {"done": True, "prompt_eval_count": 12, "eval_count": 3, "eval_duration": 50_000_000, "prompt_eval_duration": 20_000_000, "load_duration": 7_000_000}


async def test_a_real_run_records_each_model_call_with_measured_times(harness, db):
    h = harness("trusted")
    s = SessionManager(db).create(h.ctx.project["id"], model="m1", num_ctx=4096)
    await AgentEngine(db, Scripted(delay=0.2), ToolEngine()).run(h.ctx, s, "hello")
    rows = db.q("SELECT * FROM turns WHERE session_id=?", (s["id"],))
    assert len(rows) == 1
    t = rows[0]
    assert (t["model"], t["prompt_tokens"], t["completion_tokens"], t["ctx"]) == ("m1", 12, 3, 4096)
    assert 180 <= t["first_token_ms"] < 1500 and t["total_ms"] >= t["first_token_ms"] + 40         # the wait before the first token, then the generation
    assert (t["load_ms"], t["prompt_eval_ms"], t["eval_ms"]) == (7, 20, 50) and t["tokens_per_sec"] == 60.0
    assert db.one("SELECT input_tokens i, output_tokens o FROM sessions WHERE id=?", (s["id"],)) == {"i": 12, "o": 3}      # the session totals are unchanged


def test_each_conversation_says_which_models_generated_it(world):
    db, log, sm, proj, s = world
    for model, n in (("qwen3:8b", 3), ("llama3.2:3b", 1)):                                            # the user changed the model half way
        for _ in range(n):
            log.record(s["id"], model=model, usage={"prompt_eval_count": 100, "eval_count": 20}, started=0.0, first=0.1, ended=1.0)
    other = sm.create(proj["id"], title="second", model="m9")
    log.record(other["id"], model="m9", usage={"prompt_eval_count": 7, "eval_count": 3}, started=0.0, first=0.1, ended=1.0)
    rows = {r["id"]: r for r in log.sessions()["sessions"]}
    assert rows[s["id"]]["models"] == [{"model": "qwen3:8b", "calls": 3, "input": 300, "output": 60}, {"model": "llama3.2:3b", "calls": 1, "input": 100, "output": 20}]
    assert rows[other["id"]]["models"] == [{"model": "m9", "calls": 1, "input": 7, "output": 3}]                # (the session's own current model is not what it reports)
    assert log.session(s["id"])["models"] == rows[s["id"]]["models"]
    empty = sm.create(proj["id"], title="no calls yet", model="m1")
    assert {r["id"]: r for r in log.sessions()["sessions"]}[empty["id"]]["models"] == [] and log.session(empty["id"])["models"] == []
