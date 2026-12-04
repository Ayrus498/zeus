"""Per-step checkpoints. Every file write the agents make is already recorded with the content before and after (the `file_changes` table), so each step is a checkpoint: "the state of the
project's files just after change N". A MARK is the id of the last change so far; reverting to a mark undoes everything after it (an attempt, a repair round, a bad edit), file by file, and only
where the file is still as the agent left it (a file somebody else changed since is reported, never overwritten). The writing itself is in ToolEngine.revert_since, through the permission engine."""
from __future__ import annotations

from pathlib import Path


def mark(db, session_id: int | None) -> int:
    """The checkpoint "now": the id of the session's last recorded change (0 before any)."""
    if session_id is None:
        return 0
    return int((db.one("SELECT MAX(id) AS m FROM file_changes WHERE session_id=?", (session_id,)) or {}).get("m") or 0)


def steps(db, session_id: int | None, limit: int = 100) -> list[dict]:
    """The recorded steps of a session, newest first: {id (the checkpoint after this step), path, op, created, size}."""
    if session_id is None:
        return []
    return [{"id": r["id"], "path": r["path"], "op": r["op"], "created": r["created"], "size": len(r["after"] or "")}
            for r in db.q("SELECT id,path,op,created,after FROM file_changes WHERE session_id=? ORDER BY id DESC LIMIT ?", (session_id, limit))]


def plan(db, root: Path, session_id: int | None, since: int) -> list[dict]:
    """What undoing everything after checkpoint `since` takes, per file: {path, action: "restore" | "delete", content, conflict}. `conflict` is True when the file is no longer what the
    agent left (changed by someone else), and then it is left alone."""
    if session_id is None:
        return []
    rows = db.q("SELECT id,path,op,before,after FROM file_changes WHERE session_id=? AND id>? ORDER BY id", (session_id, since))
    first: dict[str, dict] = {}
    last: dict[str, dict] = {}
    for r in rows:
        first.setdefault(r["path"], r)
        last[r["path"]] = r
    out = []
    for path, f in first.items():
        p = root / path
        left = last[path]["after"]                                           # what the agent left there (None: it deleted the file)
        now = p.read_text(errors="replace") if p.is_file() else None
        conflict = now != left
        if f["before"] is None:                                              # created after the checkpoint: undoing it deletes the file (nothing to do when it is already gone)
            if now is None:
                continue
            out.append({"path": path, "action": "delete", "content": None, "conflict": conflict})
        elif now == f["before"]:
            continue                                                         # already as it was
        else:
            out.append({"path": path, "action": "restore", "content": f["before"], "conflict": conflict})
    return out
