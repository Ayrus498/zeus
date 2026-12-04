"""The pipeline's console: lines kept in <project>/.zeus/orchestrator/console.jsonl, read back by phase, forwards and backwards."""
import asyncio
import json

import pytest

from app.orchestrator import console as C
from app.orchestrator.console import Console, Sink

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import approve, orch, run, settle  # noqa: F401


def test_lines_are_numbered_stored_and_read_back_in_pages(tmp_path):
    c = Console(tmp_path)
    for i in range(1, 11):
        c.append(1 if i <= 6 else 2, "tool", f"line {i}")
    r = c.read()
    assert [x["n"] for x in r["lines"]] == list(range(1, 11)) and r["first"] == 1 and r["last"] == 10 and r["more"] is False
    assert [x["text"] for x in c.read(limit=3)["lines"]] == ["line 8", "line 9", "line 10"] and c.read(limit=3)["more"] is True          # the newest, with older ones left
    assert [x["n"] for x in c.read(after=8)["lines"]] == [9, 10]                                                                  # follow a run
    assert [x["n"] for x in c.read(before=4, limit=2)["lines"]] == [2, 3] and c.read(before=4, limit=2)["more"] is True                # scroll back
    assert [x["n"] for x in c.read(stage=2)["lines"]] == [7, 8, 9, 10] and c.read(stage=3)["lines"] == []
    assert Console(tmp_path).append(1, "tool", "after a restart") == 11                                                           # numbering goes on from the file


def test_lines_are_cut_blank_ones_skipped_and_a_damaged_file_still_reads(tmp_path):
    c = Console(tmp_path)
    c.append(1, "text", "x" * 5000)
    c.append(1, "text", "   ")
    c.append(1, "nonsense", "kind falls back")
    with open(c.file, "a") as f:
        f.write("not json\n" + '{"n": "x"}\n')
    rows = c.read()["lines"]
    assert len(rows) == 2 and len(rows[0]["text"]) == C.LINE_CHARS and rows[1]["kind"] == "notice"


def test_the_store_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "KEEP_LINES", 40)
    monkeypatch.setattr(C, "TRIM_AT", 60)
    c = Console(tmp_path)
    for i in range(1, 501):
        c.append(1, "out", f"l{i}")
    rows = c.read(limit=1000)["lines"]
    assert len(rows) <= 60 + 500 % 500 + 40 and rows[-1]["text"] == "l500" and rows[0]["n"] > 1 and c.read()["first"] == rows[0]["n"]               # the oldest are gone, the newest kept
    assert c.append(1, "out", "next") == 501


def feed(sink, *events):
    for e in events:
        sink.feed(e)


def test_events_become_console_lines_and_model_words_become_whole_lines(tmp_path):
    c = Console(tmp_path)
    s = Sink(c, 1)
    feed(s, {"type": "stage_start", "stage": 5}, {"type": "run_start", "agent": "engineer"}, {"type": "token", "text": "First line of the "}, {"type": "token", "text": "answer\nsecond"}, {"type": "token", "text": " line\n"},
         {"type": "tool_call", "name": "create_file", "args": {"path": "src/a.py"}}, {"type": "tool_result", "name": "create_file", "ok": True, "output": "Created src/a.py (10 chars)"},
         {"type": "tool_result", "name": "edit_file", "ok": False, "output": "Blocked: nope"}, {"type": "command_start", "command": "pytest -q"},
         {"type": "command_output", "run_id": "r", "stream": "stdout", "text": "..F\nFAILED t.py::t\n"}, {"type": "command_end", "exit_code": 1, "status": "completed", "duration": 2.5},
         {"type": "permission_request", "agent": "engineer", "action": "run_command", "target": "make"}, {"type": "skills_used", "skills": [{"name": "Python project"}, {"name": "Doxygen comments"}]},
         {"type": "run_end", "status": "completed"})
    got = [(r["stage"], r["kind"], r["text"]) for r in c.read()["lines"]]
    assert got[0] == (5, "notice", "engineer started")
    assert (5, "text", "First line of the answer") in got and (5, "text", "second line") in got                 # words are lines, not one moving string
    assert (5, "tool", "create_file src/a.py") in got and (5, "result", "create_file → Created src/a.py (10 chars)") in got and (5, "error", "edit_file failed: Blocked: nope") in got
    assert (5, "tool", "$ pytest -q") in got and (5, "out", "FAILED t.py::t") in got and (5, "error", "exit 1 (completed, 2.5 s)") in got
    assert any(k == "ask" and "asks permission: run_command make" in t for _, k, t in got) and (5, "notice", "skills: Python project, Doxygen comments") in got and got[-1] == (5, "end", "finished")


def test_long_model_text_wraps_and_a_chatty_command_is_cut(tmp_path):
    c = Console(tmp_path)
    s = Sink(c, 1)
    feed(s, {"type": "token", "text": ("word " * 120)}, {"type": "assistant_end"})
    lines = [r["text"] for r in c.read()["lines"]]
    assert len(lines) >= 3 and all(len(l) <= C.WRAP + 5 for l in lines) and " ".join(" ".join(lines).split()) == " ".join(("word " * 120).split())
    c2 = Console(tmp_path / "b")
    s2 = Sink(c2, 1)
    feed(s2, {"type": "command_start", "command": "yes"}, {"type": "command_output", "text": "\n".join(f"row {i}" for i in range(C.OUT_LINES_PER_COMMAND + 50))}, {"type": "command_end", "exit_code": 0, "status": "completed", "duration": 1})
    rows = [r["text"] for r in c2.read(limit=1000)["lines"]]
    assert sum(1 for t in rows if t.startswith("row ")) == C.OUT_LINES_PER_COMMAND and "… 50 more lines of output not kept" in rows


def test_the_wrapped_emit_sees_every_event_and_survives_a_console_that_breaks(tmp_path):
    c = Console(tmp_path)
    seen = []

    async def real(ev):
        seen.append(ev["type"])
    emit = Sink(c, 1).wrap(real)
    asyncio.run(emit({"type": "notice", "level": "info", "text": "hello"}))
    assert seen == ["notice"] and c.read()["lines"][0]["text"] == "hello"
    bad = Sink(c, 1)
    bad.c = None                                                                                    # (a console that fails)
    asyncio.run(bad.wrap(real)({"type": "notice", "text": "still delivered"}))
    assert seen == ["notice", "notice"]


# ------------------------------------------------------------------ in a run
def test_a_stage_leaves_its_console_in_the_project_folder_and_the_api_reads_it(orch):
    run(orch, 1)
    f = orch.p / ".zeus" / "orchestrator" / "console.jsonl"
    assert f.is_file() and all(json.loads(l)["stage"] == 1 for l in f.read_text().splitlines())
    r = orch.get(f"/api/orchestrator/{orch.pid}/console").json()
    texts = [l["text"] for l in r["lines"]]
    assert any(t.startswith("create_file") for t in texts) and r["last"] >= len(r["lines"]) and r["more"] is False and texts[-1] == "finished"
    approve(orch, 1)
    settle(orch)
    assert {l["stage"] for l in orch.get(f"/api/orchestrator/{orch.pid}/console").json()["lines"]} >= {1, 2}
    only2 = orch.get(f"/api/orchestrator/{orch.pid}/console", params={"stage": 2}).json()["lines"]
    assert only2 and {l["stage"] for l in only2} == {2}
    last = orch.get(f"/api/orchestrator/{orch.pid}/console").json()["last"]
    assert orch.get(f"/api/orchestrator/{orch.pid}/console", params={"after": last}).json()["lines"] == []
    assert orch.get(f"/api/orchestrator/{orch.pid}/console", params={"stage": 12}).status_code == 400
    assert orch.get(f"/api/orchestrator/{orch.pid}/console", params={"before": 3, "limit": 1}).json()["lines"][0]["n"] == 2
