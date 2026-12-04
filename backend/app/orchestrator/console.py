"""The console of a pipeline: what the agents do, line by line, kept on disk so it can be scrolled back through after a page reload, a restart or a day later.

`<project>/.zeus/orchestrator/console.jsonl` (`.../pipelines/<id>/console.jsonl` for a pipeline added later): one JSON line per console line {n, t, stage, kind, text}, `n` counting up for ever.
Appended as the events happen; when the file passes TRIM_AT lines the oldest are dropped down to KEEP_LINES (an atomic rewrite), so the "memory window" is bounded: at most ~6,000 lines of at most
LINE_CHARS characters (a few MB). Reading never fails on a damaged line.

The words the model writes arrive token by token; they are gathered into lines (a line ends at a line break or after WRAP characters) instead of one line that keeps changing."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path

KEEP_LINES, TRIM_AT = 4000, 6000
LINE_CHARS = 600
WRAP = 220                                          # a line of model text that has no line break is cut here
OUT_LINES_PER_COMMAND = 300                         # lines of one command's output kept (the rest is counted)
KINDS = ("tool", "text", "notice", "error", "end", "out", "result", "ask")


class Console:
    def __init__(self, orch_dir: Path):
        self.file = Path(orch_dir) / "console.jsonl"
        self._lock = threading.Lock()
        self._n: int | None = None

    # ---- writing
    def _last(self) -> int:
        if self._n is None:
            rows = self.read_all()
            self._n = rows[-1]["n"] if rows else 0
        return self._n

    def append(self, stage: int | None, kind: str, text: str) -> int:
        """Add a line; returns its number. Never raises (a console must not stop a pipeline)."""
        text = text.replace("\r", "")
        if not text.strip():
            return self._n or 0
        try:
            with self._lock:
                n = self._last() + 1
                row = {"n": n, "t": round(time.time(), 2), "stage": stage, "kind": kind if kind in KINDS else "notice", "text": text[:LINE_CHARS]}
                self.file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.file, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                self._n = n
                if n % 500 == 0:
                    self._trim()
                return n
        except OSError:
            return self._n or 0

    def _trim(self) -> None:
        rows = self.read_all()
        if len(rows) <= TRIM_AT:
            return
        keep = rows[-KEEP_LINES:]
        fd, tmp = tempfile.mkstemp(dir=self.file.parent, prefix=".console-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for r in keep:
                f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(tmp, self.file)

    # ---- reading
    def read_all(self) -> list[dict]:
        rows: list[dict] = []
        try:
            with open(self.file, encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(r, dict) and isinstance(r.get("n"), int) and isinstance(r.get("text"), str):
                        rows.append(r)
        except OSError:
            pass
        return rows

    def read(self, stage: int | None = None, after: int = 0, before: int = 0, limit: int = 200) -> dict:
        """{"lines", "first", "last", "more"}: the newest `limit` lines (or the ones after `after`, or the `limit` before `before`), for one stage or all. `first`/`last`: the numbers at the
        two ends of what is stored; `more`: older lines exist than the ones returned."""
        rows = self.read_all()
        mine = [r for r in rows if stage is None or r.get("stage") == stage]
        limit = max(1, min(int(limit), 1000))
        if after:
            out = [r for r in mine if r["n"] > after][:limit]
        elif before:
            older = [r for r in mine if r["n"] < before]
            out = older[-limit:]
        else:
            out = mine[-limit:]
        more = bool(out) and any(r["n"] < out[0]["n"] for r in mine)
        return {"lines": out, "first": rows[0]["n"] if rows else 0, "last": rows[-1]["n"] if rows else 0, "more": more}

    def clear(self) -> None:
        with self._lock:
            self.file.unlink(missing_ok=True)
            self._n = 0


class Sink:
    """Turns the events of a run into console lines. One per run; `wrap` puts it in front of the emit function the agents use."""

    def __init__(self, console: Console, stage: int | None = None):
        self.c, self.stage = console, stage
        self.buf = ""                                # model text waiting for its line break
        self.out_lines = 0                           # lines of command output of the current command
        self.cut = 0

    def wrap(self, real_emit):
        async def emit(ev: dict):
            try:
                self.feed(ev)
            except Exception:  # noqa: BLE001 - the console is a help
                pass
            await real_emit(ev)
        return emit

    def _flush(self) -> None:
        if self.buf.strip():
            self.c.append(self.stage, "text", self.buf.strip())
        self.buf = ""

    def feed(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "stage_start":
            self._flush()
            self.stage = ev.get("stage")
            return
        if t == "token":
            self.buf += str(ev.get("text", ""))
            while "\n" in self.buf:
                line, self.buf = self.buf.split("\n", 1)
                if line.strip():
                    self.c.append(self.stage, "text", line.strip())
            while len(self.buf) > WRAP:
                cut = self.buf.rfind(" ", 0, WRAP)
                cut = cut if cut > WRAP // 2 else WRAP
                self.c.append(self.stage, "text", self.buf[:cut].strip())
                self.buf = self.buf[cut:].lstrip()
            return
        if t in ("assistant_end", "run_end", "tool_call", "command_start", "permission_request"):
            self._flush()
        who = f"[{ev['agent']}] " if str(ev.get("agent", "")).startswith("subagent-") else ""
        if t == "run_start":
            self.c.append(self.stage, "notice", f"{str(ev.get('agent', 'agent')).replace('-', ' ')} started")
        elif t == "tool_call":
            a = ev.get("args") or {}
            detail = a.get("path") or a.get("command") or a.get("pattern") or a.get("goal") or ""
            self.c.append(self.stage, "tool", f"{who}{ev.get('name')} {detail}".strip())
        elif t == "tool_result":
            first = str(ev.get("output", "")).strip().split("\n")[0][:200]
            self.c.append(self.stage, "result" if ev.get("ok", True) else "error", f"{who}{ev.get('name')} {'→' if ev.get('ok', True) else 'failed:'} {first}" if first else f"{ev.get('name')} done")
        elif t == "command_start":
            self.out_lines, self.cut = 0, 0
            self.c.append(self.stage, "tool", f"$ {ev.get('command', '')}"[:LINE_CHARS])
        elif t == "command_output":
            for line in str(ev.get("text", "")).split("\n"):
                if not line.strip():
                    continue
                if self.out_lines < OUT_LINES_PER_COMMAND:
                    self.out_lines += 1
                    self.c.append(self.stage, "out", line.rstrip())
                else:
                    self.cut += 1
        elif t == "command_end":
            if self.cut:
                self.c.append(self.stage, "notice", f"… {self.cut} more lines of output not kept")
            self.c.append(self.stage, "result" if ev.get("exit_code") in (0, None) else "error", f"exit {ev.get('exit_code')} ({ev.get('status', '')}, {ev.get('duration', 0)} s)")
        elif t == "permission_request":
            self.c.append(self.stage, "ask", f"{ev.get('agent', 'agent')} asks permission: {ev.get('action')} {str(ev.get('target', ''))[:200]}")
        elif t == "permission_decision":
            self.c.append(self.stage, "ask" if ev.get("allowed") else "error", f"{ev.get('action')} {'allowed' if ev.get('allowed') else 'denied'} ({ev.get('scope', '')})")
        elif t == "notice":
            self.c.append(self.stage, "error" if ev.get("level") == "error" else "notice", str(ev.get("text", "")))
        elif t == "error":
            self.c.append(self.stage, "error", str(ev.get("message", "error")))
        elif t == "skills_used":
            self.c.append(self.stage, "notice", "skills: " + ", ".join(s.get("name", "") for s in ev.get("skills", [])))
        elif t == "todo_updated":
            todos = ev.get("todos", [])
            done = sum(1 for x in todos if x.get("status") in ("completed", "cancelled"))
            self.c.append(self.stage, "notice", f"plan {done}/{len(todos)}: " + "; ".join(f"{x.get('content', '')}" for x in todos if x.get("status") == "in_progress")[:300])
        elif t == "subagent":
            self.c.append(self.stage, "notice", f"subagent {ev.get('index')} {ev.get('status')}" + (f": {str(ev.get('goal', ''))[:160]}" if ev.get("status") == "started" else ""))
        elif t == "run_end":
            self.c.append(self.stage, "end", "finished" if ev.get("status") == "completed" else f"ended: {ev.get('status')}")
