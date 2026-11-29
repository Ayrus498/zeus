"""Token usage: what the Token usage window shows. Read-only; the numbers are written by the agent loop (agents/usagelog.py).

The window polls these every couple of seconds, so they are cheap (a few indexed queries, run off the event loop) and take the `version` the window already has:
when nothing changed they answer `{"unchanged": true}` instead of the data."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from ..guards import require_local_caller


def router(ctx) -> APIRouter:
    r = APIRouter()
    usage = ctx.usage

    async def off_loop(fn, *a):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *a)

    @r.get("/api/usage/sessions")
    async def usage_sessions(since: str | None = None, limit: int = 200):
        """Every conversation with its token totals (the window's picker) and the totals of all of them."""
        data = await off_loop(usage.sessions, max(1, min(limit, 1000)))
        return {"version": data["version"], "unchanged": True} if since and since == data["version"] else data

    @r.get("/api/usage/sessions/{sid}")
    async def usage_session(sid: int, since: str | None = None):
        """One conversation: its totals, the latency/processing summary and each model call (tokens in/out, time to first token, total time, speed)."""
        data = await off_loop(usage.session, sid)
        if data is None:
            raise HTTPException(404, "unknown conversation")
        return {"version": data["version"], "unchanged": True} if since and since == data["version"] else data

    @r.get("/api/usage/export")
    async def usage_export(request: Request, session: int | None = None):
        """The usage data as one JSON document (a download): one conversation (`?session=<id>`) or all of them. The window's Import button loads it again, on this or another computer."""
        require_local_caller(request)                                   # it names conversations and folders: only the app itself may read it
        data = await off_loop(usage.export, session)
        if data is None:
            raise HTTPException(404, "unknown conversation")
        name = f"zeus-usage-{'session-' + str(session) if session is not None else 'all'}.json"
        return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return r
