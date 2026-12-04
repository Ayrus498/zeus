"""Conversations: list / create / patch / delete, messages, executions, missions, and 'where was I' (state.json)."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from ...core import config
from ...workspace import eventlog
from ...workspace.projects import ProjectError
from ..schemas import SessionCreate, SessionFolder, SessionPatch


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

    @r.get("/api/sessions/{sid}/workspace")
    async def session_workspace(sid: int):
        """Where this conversation works: its folder, or (no folder) the folder of its own where its files are saved."""
        sess = sessions.get(sid)
        if not sess:
            raise HTTPException(404, "unknown session")
        proj = projects.get(sess["project_id"])
        if proj["scratch"]:
            ws = config.chat_workspace(sid)
            return {"folder": False, "name": None, "path": str(ws), "exists": ws.is_dir(), "project_id": None}
        return {"folder": True, "name": proj["name"], "path": proj["path"], "exists": Path(proj["path"]).is_dir(), "project_id": proj["id"]}

    @r.put("/api/sessions/{sid}/project")
    async def move_session(sid: int, b: SessionFolder, request: Request):
        """Move a conversation to another folder (an existing project, a folder to open, or back to no folder). Not while it is answering."""
        sess = sessions.get(sid)
        if not sess:
            raise HTTPException(404, "unknown session")
        rt = runtimes.get(sid)
        if rt and rt.running:
            raise HTTPException(409, "Zeus-Agent is working on this conversation; wait for it to finish or stop it first.")
        try:
            if b.project_id is not None:
                pid = proj_or_404(b.project_id)["id"]
            elif b.path:
                pid = projects.add(b.path)["id"]
            else:
                pid = projects.scratch()["id"]
        except ProjectError as e:
            raise HTTPException(400, str(e))
        sessions.set_project(sid, pid)
        record_state(sid, client_of(request))
        return {"project": projects.get(pid), "session": sessions.get(sid)}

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

    @r.get("/api/sessions/{sid}/events")
    async def session_events(sid: int, after: int = 0, names: str = "", limit: int = 200, tail: bool = False):
        """The conversation's event log (docs/EVENT_LOG_DESIGN.md): events after `after`, optionally only those whose canonical name matches one of the comma-separated `names` (`tool.*` is a
        family), at most `limit` (1 to 1000). `tail` returns the last `limit` instead of the first. `last_seq` is the newest event of the whole log, so a client knows where it stands."""
        if not sessions.get(sid):
            raise HTTPException(404, "unknown session")
        return eventlog.page(ctx.event_file(sid), after, names, limit, tail, getattr(runtimes.get(sid), "log", None))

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
