"""What the agent did in a project: the file changes it made (kept so they can be reviewed and shown as diffs) and the commands it ran.
Owns the `file_changes` and `executions` tables for reading; the tool engine writes them as it works."""
from __future__ import annotations

from ..core.database import Database, now


class Activity:
    def __init__(self, db: Database):
        self.db = db

    def record_change(self, session_id: int | None, project_id: int, path: str, op: str, before: str | None, after: str | None) -> None:
        self.db.x("INSERT INTO file_changes(session_id,project_id,path,op,before,after,created) VALUES(?,?,?,?,?,?,?)",
                  (session_id, project_id, path, op, before, after, now()))

    def changes(self, project_id: int, session_id: int | None = None) -> list[dict]:
        """Every recorded change of a project (optionally one session's), oldest first."""
        return self.db.q("SELECT id,path,op,before,after FROM file_changes WHERE project_id=?"
                         + (" AND session_id=?" if session_id else "") + " ORDER BY id",
                         (project_id, session_id) if session_id else (project_id,))

    def changes_of(self, project_id: int, path: str, session_id: int | None = None) -> list[dict]:
        """The changes of one file, oldest first."""
        return self.db.q("SELECT op,before,after FROM file_changes WHERE project_id=? AND path=?"
                         + (" AND session_id=?" if session_id else "") + " ORDER BY id",
                         (project_id, path, session_id) if session_id else (project_id, path))

    def executions(self, project_id: int, session_id: int | None = None) -> list[dict]:
        """The last 100 commands run in a project (optionally one session's), newest first."""
        q = "SELECT id,session_id,command,started,finished,exit_code,status,output FROM executions WHERE project_id=?"
        a: list = [project_id]
        if session_id:
            q += " AND session_id=?"
            a.append(session_id)
        return self.db.q(q + " ORDER BY id DESC LIMIT 100", a)
