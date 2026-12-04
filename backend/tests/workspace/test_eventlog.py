"""The event log: every event wrapped in an envelope and appended as one JSON line; resumable numbering, caps, redaction, segments, damage tolerance."""
import json
import os
import stat
import time

from app.workspace import eventlog
from app.workspace.eventlog import EventLog, read, segments


def make(tmp_path, uid="u1"):
    return EventLog(uid, lambda: tmp_path / "events" / f"{uid}.jsonl")


def lines(tmp_path, uid="u1"):
    return [json.loads(x) for x in (tmp_path / "events" / f"{uid}.jsonl").read_text().splitlines()]


def test_events_get_an_envelope_with_gap_free_numbers_and_both_names(tmp_path):
    log = make(tmp_path)
    log.stamp({"type": "run_start", "agent": "engineer", "session_id": 3})
    log.stamp({"type": "tool_call", "name": "create_file", "args": {"path": "a.py"}, "agent": "engineer", "stage": 5})
    log.stamp({"type": "run_end", "status": "completed"})
    ev = lines(tmp_path)
    assert [e["seq"] for e in ev] == [1, 2, 3] and [e["name"] for e in ev] == ["run.start", "tool.start", "run.end"] and ev[1]["type"] == "tool_call"
    assert ev[1]["data"] == {"name": "create_file", "args": {"path": "a.py"}} and ev[1]["agent"] == "engineer" and ev[1]["stage"] == 5 and "session_id" not in ev[1]["data"]
    assert ev[0]["v"] == 1 and ev[0]["session"] == "u1" and ev[0]["run"] == ev[1]["run"] == ev[2]["run"]                    # one run id from run.start to run.end
    log.stamp({"type": "notice", "text": "after"})
    assert "run" not in lines(tmp_path)[3]


def test_tokens_are_not_stored_and_unknown_types_are_kept_and_counted(tmp_path):
    log = make(tmp_path)
    assert log.stamp({"type": "token", "text": "hel"}) is None
    log.stamp({"type": "something_new", "x": 1})
    assert [e["name"] for e in lines(tmp_path)] == ["unknown.something_new"] and log.unknown == {"something_new": 1}


def test_numbering_continues_after_a_restart_even_with_a_damaged_last_line(tmp_path):
    log = make(tmp_path)
    for i in range(3):
        log.stamp({"type": "notice", "text": str(i)})
    with open(tmp_path / "events" / "u1.jsonl", "a") as f:
        f.write('{"v": 1, "seq": 4, "na')                                                                  # a crash in the middle of a line
    again = make(tmp_path)
    again.stamp({"type": "notice", "text": "next"})
    assert [e["seq"] for e in read(tmp_path / "events" / "u1.jsonl")] == [1, 2, 3, 4]                       # (the damaged line is skipped; the new event is 4)


def test_command_output_is_gathered_and_written_once_at_the_end_with_its_length(tmp_path):
    log = make(tmp_path)
    for i in range(50):
        assert log.stamp({"type": "command_output", "run_id": "c1", "stream": "stdout", "text": "line %d\n" % i * 20}) is None
    log.stamp({"type": "command_end", "run_id": "c1", "exit_code": 0})
    ev = lines(tmp_path)
    assert [e["name"] for e in ev] == ["command.output", "command.end"] and ev[0]["data"]["text_length"] > 4000 and len(ev[0]["data"]["text"]) <= 4100


def test_tool_output_is_capped_with_its_hash_and_secrets_are_redacted(tmp_path):
    log = make(tmp_path)
    log.stamp({"type": "tool_result", "name": "run_command", "ok": True, "output": "x" * 9000 + " ghp_" + "a" * 30})
    log.stamp({"type": "assistant_end", "text": "use sk-" + "b" * 30 + " and password=hunter22abc", "has_tool_calls": False})
    a, b = lines(tmp_path)
    assert len(a["data"]["output"]) <= 4003 and a["data"]["output_length"] > 9000 and len(a["data"]["output_sha256"]) == 64
    assert "sk-bbbb" not in json.dumps(b) and "hunter22abc" not in json.dumps(b) and "[redacted]" in b["data"]["text"]
    assert "ghp_" not in json.dumps(a)


def test_the_file_and_folder_are_private(tmp_path):
    make(tmp_path).stamp({"type": "notice", "text": "x"})
    assert stat.S_IMODE(os.stat(tmp_path / "events" / "u1.jsonl").st_mode) == 0o600


def test_a_full_file_becomes_a_closed_segment_and_reading_spans_them(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "SEGMENT_BYTES", 600)
    log = make(tmp_path)
    for i in range(30):
        log.stamp({"type": "notice", "text": "message number %d" % i})
    path = tmp_path / "events" / "u1.jsonl"
    segs = segments(path)
    assert len(segs) > 2 and segs[-1] == path and segs[0].name == "u1.000001.jsonl"
    assert [e["seq"] for e in read(path)] == list(range(1, 31))                                              # one ordered stream across the segments
    assert [e["seq"] for e in read(path, after=25)] == [26, 27, 28, 29, 30]
    assert [e["seq"] for e in read(path, names=["notice"], limit=3)] == [1, 2, 3]
    assert make(tmp_path).stamp({"type": "notice", "text": "after a restart"})["seq"] == 31                    # numbering carries on across files
    eventlog.remove(path)
    assert segments(path) == []


def test_old_and_excess_closed_segments_are_pruned_but_never_the_current_file(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "SEGMENT_BYTES", 300)
    monkeypatch.setattr(eventlog, "KEEP_BYTES", 900)
    log = make(tmp_path)
    for i in range(60):
        log.stamp({"type": "notice", "text": "message number %d" % i})
    path = tmp_path / "events" / "u1.jsonl"
    assert path.is_file() and sum(p.stat().st_size for p in segments(path)) <= 900 + 400
    old = segments(path)[0]
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    EventLog.prune(path)
    assert old not in segments(path) and path.is_file()


def test_a_log_that_cannot_be_written_drops_events_and_counts_them_without_raising(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    log = EventLog("u1", lambda: blocked / "events" / "u1.jsonl")
    assert log.stamp({"type": "notice", "text": "x"}) is not None and log.dropped == 1


def test_a_disabled_log_writes_nothing(tmp_path):
    log = EventLog("u1", lambda: tmp_path / "events" / "u1.jsonl", lambda: False)
    log.stamp({"type": "notice", "text": "x"})
    assert not (tmp_path / "events").exists()
