"""The token usage of a conversation, kept with the conversation (see workspace/layout.py): `<project>/.zeus/<chat|orchestrator>/usage/<session uid>.jsonl`, or `~/.zeus/chat/<uid>/usage.jsonl` for a conversation with no folder: one JSON line per model call, appended (and synced) the moment the call ends.

The database (`turns`) is what the Token usage window reads, but a database can be lost (deleted, recreated, a reset of the app's data). The session file under `.zeus/sessions/` keeps the
totals; these files keep every call, so the graphs come back. Three defences:
  1. every call is written to the file as it is recorded (append-only: an interruption can cost the last line, never earlier ones);
  2. at start-up, and whenever a conversation is restored, the file and the database are made to agree both ways (`reconcile`): calls the database lacks are loaded from the file, calls only the
     database has (from before this existed) are written to the file;
  3. reading is tolerant: a damaged line is skipped, never the whole file, and a rewrite is atomic and keeps the old file as `.bak` until the next one.
Nothing here reads a path from the file: the location is built from the project and the session's uid."""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from pathlib import Path

from . import layout

log = logging.getLogger("zeus.usagefiles")
COLUMNS = ("created", "model", "ctx", "prompt_tokens", "completion_tokens", "first_token_ms", "total_ms", "load_ms", "prompt_eval_ms", "eval_ms", "tokens_per_sec", "tool_calls")
MAX_LINES = 200_000                                   # calls read back from one file
MAX_BYTES = 64 * 1024 * 1024
_lock = threading.Lock()


def where(db, sid: int, home: Path | None = None) -> dict | None:
    """Where the usage file of a conversation is: {"file": Path, "root": the folder that must exist for it to be written (None: the tool's own folder, made when needed)}; None for an unknown conversation."""
    row = db.one("SELECT s.uid, s.scope, p.path FROM sessions s JOIN projects p ON p.id=s.project_id WHERE s.id=?", (sid,))
    if not row or not layout.valid_uid(row["uid"]):
        return None
    scratch = layout.is_scratch(row["path"])
    loc = layout.locate(row["path"], scratch, row["scope"] or "chat", row["uid"], home)
    return {"file": loc["usage"], "root": None if scratch else Path(row["path"]), "uid": row["uid"], "path": row["path"], "scope": row["scope"] or "chat"}


def clean(t: dict) -> dict | None:
    """One call as stored: only the known fields, numbers as numbers, text as short text. None when it is not a call."""
    if not isinstance(t, dict) or not isinstance(t.get("created"), (int, float)) or isinstance(t.get("created"), bool):
        return None
    out: dict = {}
    for k in COLUMNS:
        v = t.get(k)
        if k == "model":
            out[k] = v[:200] if isinstance(v, str) else None
        elif isinstance(v, bool) or not (v is None or isinstance(v, (int, float))):
            out[k] = None if k not in ("prompt_tokens", "completion_tokens", "total_ms", "tool_calls") else 0
        else:
            out[k] = v if v is not None or k not in ("prompt_tokens", "completion_tokens", "total_ms", "tool_calls") else 0
    return out


def key(t: dict) -> tuple:
    return (round(float(t["created"]), 3), t.get("model"), t.get("prompt_tokens"), t.get("completion_tokens"), t.get("total_ms"))


def append(loc: dict, turn: dict) -> bool:
    """Add one call to the conversation's file (`loc`: from `where`). Nothing is written when the project folder is gone, so a deleted folder is not made again. Never raises."""
    p = loc["file"]
    t = clean(turn)
    if not t or (loc["root"] is not None and not loc["root"].is_dir()):
        return False
    try:
        with _lock:
            p.parent.mkdir(parents=True, exist_ok=True)
            gi = (loc["root"] / ".zeus" / ".gitignore") if loc["root"] is not None else None
            if gi is not None and not gi.exists():
                gi.write_text("*\n")
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(t, separators=(",", ":")) + "\n")
                f.flush()
                os.fsync(f.fileno())
        return True
    except OSError as e:
        log.warning("could not write the usage of a model call to %s: %s", p, e)
        return False


def read(loc: dict) -> list[dict]:
    """The calls in the file, oldest first; damaged lines are skipped."""
    p = loc["file"]
    if not p.is_file() or p.is_symlink():
        return []
    try:
        if p.stat().st_size > MAX_BYTES:
            return []
        out = []
        with open(p, encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if i >= MAX_LINES:
                    break
                try:
                    t = clean(json.loads(line))
                except ValueError:
                    continue
                if t:
                    out.append(t)
        return out
    except OSError:
        return []


def write_all(loc: dict, turns: list[dict]) -> bool:
    """Replace the file with these calls, atomically; the file it replaces stays beside it as .bak."""
    p = loc["file"]
    if loc["root"] is not None and not loc["root"].is_dir():
        return False
    try:
        with _lock:
            p.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".usage-")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                for t in turns:
                    f.write(json.dumps(t, separators=(",", ":")) + "\n")
                f.flush()
                os.fsync(f.fileno())
            if p.is_file():
                os.replace(p, p.with_suffix(".jsonl.bak"))
            os.replace(tmp, p)
        return True
    except OSError as e:
        log.warning("could not rewrite %s: %s", p, e)
        return False


def remove(loc: dict) -> None:
    p = loc["file"]
    for f in (p, p.with_suffix(".jsonl.bak")):
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass


def reconcile(db, sid: int, home: Path | None = None) -> dict:
    """Make the database and the file agree for one conversation. Returns {"loaded": calls put into the database, "saved": calls the file did not have}."""
    loc = where(db, sid, home)
    if not loc or (loc["root"] is not None and not loc["root"].is_dir()):
        return {"loaded": 0, "saved": 0}
    filed = read(loc)
    have = db.q("SELECT " + ",".join(COLUMNS) + " FROM turns WHERE session_id=? ORDER BY id", (sid,))
    in_db = {key(t) for t in have}
    in_file = {key(t) for t in filed}
    missing_in_db = [t for t in filed if key(t) not in in_db]
    for t in missing_in_db:
        db.x("INSERT INTO turns(session_id," + ",".join(COLUMNS) + ") VALUES(?," + ",".join("?" for _ in COLUMNS) + ")", (sid, *[t[c] for c in COLUMNS]))
    missing_in_file = [clean(t) for t in have if key(t) not in in_file]
    saved = 0
    if missing_in_file or (missing_in_db and not filed):
        merged = sorted([*filed, *[t for t in missing_in_file if t]], key=lambda t: t["created"])
        if merged and write_all(loc, merged):
            saved = len(missing_in_file)
    return {"loaded": len(missing_in_db), "saved": saved}


def reconcile_all(db, home: Path | None = None) -> dict:
    """At start-up: every conversation. Cheap when nothing differs (one count per conversation and a file read only where there is a file or there are calls)."""
    total = {"loaded": 0, "saved": 0}
    try:
        for r in db.q("SELECT s.id, (SELECT COUNT(*) FROM turns t WHERE t.session_id=s.id) AS n FROM sessions s"):
            loc = where(db, r["id"], home)
            if loc and (r["n"] or loc["file"].is_file()):
                out = reconcile(db, r["id"], home)
                total["loaded"] += out["loaded"]
                total["saved"] += out["saved"]
    except Exception as e:  # noqa: BLE001 - start-up must not fail over usage files
        log.warning("could not reconcile the usage files: %s", e)
    return total
