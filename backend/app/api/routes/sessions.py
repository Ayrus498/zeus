"""Conversations: list / create / patch / delete, messages, executions, missions, and 'where was I' (state.json)."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from ..schemas import SessionCreate, SessionPatch


def router(ctx) -> APIRouter:
    r = APIRouter()
    projects = ctx.projects
    db, sessions, state_store, runtimes, client_of, record_state, proj_or_404 = ctx.db, ctx.sessions, ctx.state_store, ctx.runtimes, ctx.client_of, ctx.record_state, ctx.proj_or_404

    @r.get("/api/state")
    async def get_state():
        """The remembered last conversation (see persistence/state.py) and whether it can still be resumed."""
        doc = state_store.read()
        out = {"state": doc, "path": str(state_store.path), "resolved": None}
        proj, sess = None, None
        pr = doc.get("project")
        if pr and Path(pr["path"]).is_dir():
            proj = projects.by_path(pr["path"])
        sd = doc.get("session") or {}
        if sd.get("uid"):
            sess = sessions.by_uid(sd["uid"])
        if not sess and sd.get("id"):
            sess = sessions.get(sd["id"])
        if sess and not proj:
            proj = projects.row(sess["project_id"])
            if proj and not Path(proj["path"]).is_dir():
                proj = None
        if doc and (proj or sess):
            out["resolved"] = {"project": proj, "session": sess,
                               "model": doc.get("model"), "num_ctx": doc.get("num_ctx"), "permission_mode": doc.get("permission_mode")}
        return out

    @r.post("/api/sessions/{sid}/open")
    async def open_session(sid: int, request: Request):
        if not sessions.get(sid):
            raise HTTPException(404, "unknown session")
        record_state(sid, client_of(request))
        return {"ok": True}

    @r.get("/api/sessions")
    async def list_sessions(project_id: int | None = None):
        return sessions.list(project_id)

    @r.post("/api/sessions")
    async def create_session(b: SessionCreate, request: Request):
        pid = b.project_id if b.project_id is not None else projects.scratch()["id"]
        proj_or_404(pid)
        model = b.model or db.get_setting("default_model")
        ctx = b.num_ctx or int(db.get_setting("default_num_ctx", "16384"))
        sess = sessions.create(pid, b.title or "New session", model, ctx, b.agent)
        record_state(sess["id"], client_of(request))
        return sess

    @r.patch("/api/sessions/{sid}")
    async def patch_session(sid: int, b: SessionPatch, request: Request):
        sess = sessions.get(sid)
        if not sess:
            raise HTTPException(404, "unknown session")
        out = sessions.update(sid, **b.model_dump())
        record_state(sid, client_of(request))
        return out

    @r.delete("/api/sessions/{sid}")
    async def delete_session(sid: int):
        rt = runtimes.pop(sid, None)
        if rt and rt.task:
            rt.reject_all(); rt.task.cancel()
        sessions.delete(sid)
        return {"ok": True}

    @r.get("/api/sessions/{sid}/messages")
    async def session_messages(sid: int):
        if not sessions.get(sid):
            raise HTTPException(404, "unknown session")
        return sessions.messages(sid)

    @r.get("/api/executions")
    async def executions(project_id: int, session_id: int | None = None):
        return ctx.activity.executions(project_id, session_id)

    @r.get("/api/sessions/{sid}/missions")
    async def session_missions(sid: int):
        if not sessions.get(sid):
            raise HTTPException(404, "unknown session")
        rows = sessions.missions(sid)
        for r in rows:
            for k in ("criteria", "plan", "log"):
                try:
                    r[k] = json.loads(r[k])
                except Exception:
                    r[k] = [] if k != "plan" else {}
        return rows

    return r
