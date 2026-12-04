"""The event log: one append-only, typed record of what happens in a conversation (design: docs/EVENT_LOG_DESIGN.md).

`SessionRuntime.emit` is the one place events are written: every event is wrapped in an envelope {v, seq, t, session, run, name, type, agent, stage, data} and appended as one JSON line to
`<project>/.zeus/<chat|orchestrator>/events/<uid>.jsonl` (a chat without a folder: `~/.zeus/chat/<uid>/events.jsonl`). `seq` is 1, 2, 3 ... per conversation with no gaps, so a client can
resume from the last one it saw. A file that passes SEGMENT_BYTES is closed as `<uid>.000001.jsonl` and a new one starts; old closed segments go by age and total size.

The log is never read to build a prompt (`messages` is the model's input), tools and the kernel never write it directly (they call `ctx.emit`), and a log that cannot be written never stops a
run: events are dropped, counted, and one notice says so. Strings that look like secrets are redacted in the logged copy only."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Iterator

VERSION = 1
SEGMENT_BYTES = 8 * 1024 * 1024                 # a file past this is closed and a new one starts
KEEP_DAYS = 30                                  # closed segments older than this go...
KEEP_BYTES = 200 * 1024 * 1024                  # ...and the oldest go while the folder holds more than this (the current file is never removed)
OUTPUT_CAP = 4000                               # tool and command output kept per event (the full output stays in `messages`)
STRING_CAP = 50_000                             # any other string

# legacy type -> (canonical name, policy). policy: "persist", "sync" (persist and fsync: audit and run boundaries), "ephemeral" (sent to the window, not stored)
EVENTS: dict[str, tuple[str, str]] = {
    "run_start": ("run.start", "sync"), "run_end": ("run.end", "sync"),
    "model_selected": ("model.selected", "persist"), "model_loading": ("model.loading", "persist"), "model_ready": ("model.ready", "persist"),
    "model_request": ("model.request", "persist"), "model_escalated": ("model.escalated", "persist"), "fix_round": ("fix.round", "persist"), "review_verdict": ("review.verdict", "persist"), "token": ("model.token", "ephemeral"), "assistant_end": ("model.text", "persist"), "usage": ("model.usage", "persist"),
    "tool_call": ("tool.start", "persist"), "tool_result": ("tool.result", "persist"),
    "command_start": ("command.start", "persist"), "command_output": ("command.output", "persist"), "command_end": ("command.end", "persist"),
    "permission_request": ("permission.asked", "sync"), "permission_decision": ("permission.decided", "sync"), "clarified": ("clarify.answered", "persist"),
    "file_change": ("file.changed", "persist"), "write_refused": ("policy.refused", "persist"), "sandbox": ("sandbox.run", "persist"), "sandbox_denied": ("sandbox.denied", "persist"),
    "compaction": ("context.compacted", "persist"), "context_trimmed": ("context.trimmed", "persist"),
    "notice": ("notice", "persist"), "error": ("error", "sync"),
    "todo_updated": ("todo.updated", "persist"), "subagent": ("subagent", "persist"), "skills_used": ("skills.used", "persist"), "skill_saved": ("skill.saved", "persist"),
    "memory_saved": ("memory.saved", "persist"),
    "mission_start": ("mission.start", "persist"), "mission_round": ("mission.round", "persist"), "mission_check": ("mission.check", "persist"),
    "mission_verifying": ("mission.verifying", "persist"), "mission_end": ("mission.end", "persist"),
    "stage_start": ("stage.start", "persist"), "orchestrator": ("orchestrator", "persist"),
}
ENVELOPE_KEYS = {"type", "session_id", "agent", "stage", "run"}

SECRETS = re.compile(
    r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|gh[ousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)|(?i:bearer)\s+[A-Za-z0-9._~+/=-]{20,}|"
    r"(?i:(?:password|passwd|secret|api[_-]?key|token)\s*[=:]\s*)[^\s'\"]{6,})")


def redact(text: str) -> str:
    return SECRETS.sub("[redacted]", text)


def _clean(v, cap: int = STRING_CAP):
    """The logged copy of a value: strings redacted and capped, containers walked."""
    if isinstance(v, str):
        v = redact(v)
        return v if len(v) <= cap else v[:cap] + f"...[{len(v) - cap} more characters]"
    if isinstance(v, dict):
        return {k: _clean(x, cap) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x, cap) for x in v]
    return v


def _capped_output(data: dict) -> dict:
    """tool.result / command.output: `output` / `text` kept to OUTPUT_CAP with its full length and sha256."""
    for key in ("output", "text"):
        s = data.get(key)
        if isinstance(s, str) and len(s) > OUTPUT_CAP:
            data = {**data, key: s[:OUTPUT_CAP] + "...", f"{key}_length": len(s), f"{key}_sha256": hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()}
    return data


def _last_seq(path: Path) -> int:
    """The `seq` of the last good line of a file (0 when none): read from the end, a damaged last line is skipped."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            f.seek(max(0, size - 65536))
            lines = f.read().splitlines()
    except OSError:
        return 0
    for line in reversed(lines):
        try:
            return int(json.loads(line)["seq"])
        except (ValueError, KeyError, TypeError):
            continue
    return 0


def segments(path: Path) -> list[Path]:
    """The closed segments of a log (oldest first) and then the current file, whichever exist."""
    stem = path.name[:-len(".jsonl")]
    closed = sorted(p for p in path.parent.glob(f"{stem}.*.jsonl") if re.fullmatch(re.escape(stem) + r"\.\d{6}\.jsonl", p.name))
    return closed + ([path] if path.is_file() else [])


def read(path: Path, after: int = 0, names: list[str] | None = None, limit: int | None = None) -> Iterator[dict]:
    """The events of a log in order: those after `after`, optionally only those whose name matches one of `names` (`tool.*` matches the family). Damaged lines are skipped."""
    want = [n[:-1] if n.endswith("*") else n for n in (names or [])]
    star = [n.endswith("*") for n in (names or [])]
    sent = 0
    for seg in segments(path):
        try:
            f = open(seg, "rb")
        except OSError:
            continue
        with f:
            for line in f:
                try:
                    ev = json.loads(line)
                    seq = int(ev["seq"])
                except (ValueError, KeyError, TypeError):
                    continue
                if seq <= after:
                    continue
                if want and not any(ev.get("name", "").startswith(w) if s else ev.get("name") == w for w, s in zip(want, star)):
                    continue
                yield ev
                sent += 1
                if limit and sent >= limit:
                    return


def page(path: Path, after: int = 0, names: str = "", limit: int = 200, tail: bool = False, log: "EventLog | None" = None) -> dict:
    """One page of a log for a client: events after `after` whose canonical name matches the comma-separated `names` (`tool.*` is a family), at most `limit` (1 to 1000); `tail` takes the last
    ones instead of the first. `last_seq` is the newest event of the whole log, `dropped` how many the writer could not store."""
    from collections import deque
    want = [n.strip() for n in names.split(",") if n.strip()]
    limit = max(1, min(limit, 1000))
    events = list(deque(read(path, after, want), maxlen=limit)) if tail else list(read(path, after, want, limit))
    segs = segments(path)
    last = log.seq if log and log.seq is not None else (_last_seq(segs[-1]) if segs else 0)
    return {"events": events, "last_seq": last, "dropped": log.dropped if log else 0}


class EventLog:
    """The log of one conversation. `where()` gives the file now (a conversation can move: it got a folder, the Orchestrator took it); `seq` carries on across the move."""

    def __init__(self, session_uid: str, where, enabled=lambda: True):
        self.uid, self.where, self.enabled = session_uid, where, enabled
        self.seq: int | None = None
        self.run: str | None = None
        self.dropped = 0
        self.unknown: dict[str, int] = {}
        self._warned = False
        self._cmd: dict = {}                                   # command run id -> the output so far (written once, at command_end)

    # ------------------------------------------------------------ writing
    def stamp(self, event: dict) -> dict | None:
        """The envelope for an event, None when it is not stored (ephemeral, or the log is off). The caller sends the event on either way."""
        legacy = str(event.get("type", ""))
        name, policy = EVENTS.get(legacy, (f"unknown.{legacy or 'event'}", "persist"))
        if legacy not in EVENTS:
            self.unknown[legacy] = self.unknown.get(legacy, 0) + 1
        if legacy == "run_start":
            self.run = event.get("run") or uuid.uuid4().hex[:12]
        run = event.get("run") or self.run
        data = {k: v for k, v in event.items() if k not in ENVELOPE_KEYS}
        if legacy == "command_output":                         # gathered per command, written at its end
            c = self._cmd.setdefault(event.get("run_id"), {"text": "", "n": 0})
            c["n"] += len(str(event.get("text", "")))
            c["text"] = (c["text"] + str(event.get("text", "")))[:OUTPUT_CAP * 2]
            return None
        if legacy == "command_end":
            c = self._cmd.pop(event.get("run_id"), None)
            if c and c["text"]:
                self._write(self._envelope("command_output", "command.output", event, {"run_id": event.get("run_id"), "text": c["text"], "text_length": c["n"]}, run), False)
        if legacy == "run_end":
            for rid, c in list(self._cmd.items()):
                self._write(self._envelope("command_output", "command.output", event, {"run_id": rid, "text": c["text"], "text_length": c["n"]}, run), False)
            self._cmd.clear()
        if policy == "ephemeral":
            return None
        env = self._envelope(legacy, name, event, data, run)
        self._write(env, policy == "sync")
        if legacy == "run_end":
            self.run = None
        return env

    def _envelope(self, legacy: str, name: str, event: dict, data: dict, run) -> dict:
        data = _capped_output(data) if name in ("tool.result", "command.output") else data
        env = {"v": VERSION, "seq": 0, "t": round(time.time(), 3), "session": self.uid, "name": name, "type": legacy}
        if run:
            env["run"] = run
        for k in ("agent", "stage"):
            if event.get(k) is not None:
                env[k] = event[k]
        env["data"] = _clean(data)
        return env

    def _write(self, env: dict, sync: bool) -> None:
        if not self.enabled():
            return
        try:
            path = Path(self.where())
            path.parent.mkdir(parents=True, exist_ok=True)
            if self.seq is None:
                self.seq = max((_last_seq(p) for p in segments(path)[-2:]), default=0)
                if path.is_file() and path.stat().st_size:
                    with open(path, "rb+") as f:                                                              # a crash left half a line: a new line starts the next event
                        f.seek(-1, os.SEEK_END)
                        if f.read(1) != b"\n":
                            f.write(b"\n")
            self.seq += 1
            env["seq"] = self.seq
            line = (json.dumps(env, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
            if path.is_file() and path.stat().st_size + len(line) > SEGMENT_BYTES:
                self._rotate(path)
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, line)
                if sync:
                    os.fsync(fd)
            finally:
                os.close(fd)
        except Exception:  # noqa: BLE001 - a log that cannot be written never stops a run
            self.dropped += 1

    def _rotate(self, path: Path) -> None:
        stem = path.name[:-len(".jsonl")]
        n = len([p for p in path.parent.glob(f"{stem}.*.jsonl") if re.fullmatch(re.escape(stem) + r"\.\d{6}\.jsonl", p.name)]) + 1
        path.rename(path.with_name(f"{stem}.{n:06d}.jsonl"))
        self.prune(path)

    @staticmethod
    def prune(path: Path) -> None:
        """Closed segments by age and total size, oldest first. The current file is never removed."""
        closed = [p for p in segments(path) if p != path]
        cutoff = time.time() - KEEP_DAYS * 86400
        total = sum(p.stat().st_size for p in closed + ([path] if path.is_file() else []) if p.exists())
        for p in closed:
            try:
                if p.stat().st_mtime < cutoff or total > KEEP_BYTES:
                    total -= p.stat().st_size
                    p.unlink()
            except OSError:
                continue


def remove(path: Path) -> None:
    """Delete a conversation's whole log (every segment)."""
    for p in segments(path):
        if not p.is_symlink():
            p.unlink(missing_ok=True)
