from __future__ import annotations
import json
import uuid

from ..core.database import Database, now


class SessionManager:
    def __init__(self, db: Database):
        self.db = db
        self.files = None   # optional ZeusFiles mirror, set by the app

    def create(self, project_id: int, title: str = "New session", model: str | None = None, num_ctx: int | None = None, agent: str | None = None, scope: str = "chat") -> dict:
        t = now()
        sid = self.db.x("INSERT INTO sessions(project_id,title,model,num_ctx,created,updated,uid,agent,scope) VALUES(?,?,?,?,?,?,?,?,?)",
                        (project_id, title, model, num_ctx, t, t, uuid.uuid4().hex, agent, scope if scope in ("chat", "orchestrator") else "chat"))
        self._changed(sid)
        return self.get(sid)

    def _changed(self, sid: int):
        if self.files:
            self.files.schedule(sid)

    def get(self, sid: int) -> dict | None:
        return self.db.one("SELECT * FROM sessions WHERE id=?", (sid,))

    def by_uid(self, uid: str) -> dict | None:
        return self.db.one("SELECT * FROM sessions WHERE uid=?", (uid,))

    def set_project(self, sid: int, project_id: int) -> None:
        self.db.x("UPDATE sessions SET project_id=? WHERE id=?", (project_id, sid))
        self._changed(sid)

    def clear_summary(self, sid: int) -> None:
        self.db.x("UPDATE sessions SET summary=NULL, summary_msgs=0, summary_updated=NULL WHERE id=?", (sid,))

    def transcript(self, sid: int, limit: int = 60) -> list[dict]:
        """The last `limit` user, assistant and tool messages of a conversation, oldest first (what a skill or a summary is written from)."""
        rows = self.db.q("SELECT role, content, tool_name FROM messages WHERE session_id=? AND role IN ('user','assistant','tool') ORDER BY id DESC LIMIT ?", (sid, limit))
        return rows[::-1]

    def missions(self, sid: int) -> list[dict]:
        return self.db.q("SELECT * FROM missions WHERE session_id=? ORDER BY id", (sid,))

    def list(self, project_id: int | None = None) -> list[dict]:
        if project_id:
            return self.db.q("SELECT * FROM sessions WHERE project_id=? ORDER BY updated DESC", (project_id,))
        return self.db.q("SELECT s.* FROM sessions s JOIN projects p ON p.id=s.project_id WHERE p.kind='chat' ORDER BY s.updated DESC LIMIT 50")      # the recent chats: not the Orchestrator's own conversations

    def update(self, sid: int, **fields) -> dict:
        allowed = {k: v for k, v in fields.items() if k in ("title", "model", "num_ctx") and v is not None}
        for k, v in allowed.items():
            self.db.x(f"UPDATE sessions SET {k}=? WHERE id=?", (v, sid))
        self._changed(sid)
        return self.get(sid)

    def delete(self, sid: int):
        if self.files:
            self.files.remove_session(sid)
        self.db.x("DELETE FROM sessions WHERE id=?", (sid,))

    def messages(self, sid: int) -> list[dict]:
        rows = self.db.q("SELECT * FROM messages WHERE session_id=? ORDER BY id", (sid,))
        for r in rows:
            r["tool_calls"] = json.loads(r["tool_calls"]) if r["tool_calls"] else None
        return rows

    def auto_title(self, sid: int, text: str):
        s = self.get(sid)
        if s and s["title"] == "New session":
            self.update(sid, title=" ".join(text.split())[:48] or "New session")
