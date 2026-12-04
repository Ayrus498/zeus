"""The Debug prompt: the owner reports an error, a debugger agent fixes it and starts the project again to confirm."""
from __future__ import annotations

import asyncio
import time
import uuid

from fastapi import HTTPException, Request

from ....orchestrator.console import Console, Sink
from ....orchestrator.runlog import RunLog
from ....orchestrator.stages import DEBUG
from ....orchestrator.state import Store
from ....toolchain.engine import ToolContext
from ....toolchain.permissions import parse_custom
from ....workspace import agentkit
from ...guards import require_local_caller
from ...schemas import OrchDebugIn


def mount(r, o) -> None:
    ctx, db, ensure_session, installed, launch, model_for, pipeline_, projects, sandbox_for, sessions, sid_of, store_of = o.ctx, o.db, o.ensure_session, o.installed, o.launch, o.model_for, o.pipeline_, o.projects, o.sandbox_for, o.sessions, o.sid_of, o.store_of

    # ------------------------------------------------------------------ Debug: the user's own prompt for errors and concerns, answered by a debugger agent that fixes the code
    def debug_view(proj: dict, store: Store, have: set[str]) -> dict:
        state = store.load()
        sid = sid_of(state)
        rt = ctx.runtimes.get(sid) if sid else None
        entries = state["debug"]
        running = next((d for d in entries if d["status"] == "running"), None)
        steps = []
        if running and running.get("run"):
            steps = [{"tool": e.get("tool"), "args": e.get("args"), "ok": e.get("ok", True), "t": e.get("t")} for e in RunLog(store.dir).read(running["run"]) if e.get("kind") == "step" and e.get("stage") == 9][-15:]
        busy = bool(rt and rt.running)
        return {"entries": list(reversed(entries)), "running": bool(running) and busy, "busy": busy, "steps": steps, "model": model_for(state, DEBUG.role, have),
                "context": {"launch_log": (store.dir / "launch.log").is_file(), "test_results": store.read_doc("07-test-results.md") is not None, "request": bool(state.get("request"))}}

    @r.get("/api/orchestrator/{pid}/debug")
    async def get_debug(pid: int, pipeline: str = "main"):
        """The debug conversation of this pipeline: the reports, what the debugger found and changed, and (while one runs) its latest steps."""
        proj, store = store_of(pid, pipeline)
        state = store.load()
        rt = ctx.runtimes.get(sid_of(state)) if sid_of(state) else None
        if not (rt and rt.running):                                                          # a run that was cut short (the app closed) is not still running
            stale = [d for d in state["debug"] if d["status"] == "running"]
            if stale:
                store.mutate(state, lambda s: [d.update(status="failed", summary="The run was interrupted.") for d in s["debug"] if d["status"] == "running"])
        return debug_view(proj, store, await installed())

    @r.post("/api/orchestrator/{pid}/debug")
    async def post_debug(pid: int, b: OrchDebugIn, request: Request, pipeline: str = "main"):
        """Report an error or a concern: the debugger agent investigates the project, fixes what it finds, runs the tests again and answers. It writes files and runs commands, so it asks permission
        like any stage. It can be used as often as needed, at any time there is a request."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        state = store.reconcile(store.load())
        if not state.get("request"):
            raise HTTPException(409, "Describe the project first (the request of the pipeline): there is nothing to debug yet.")
        have = await installed()
        model = debug_view(proj, store, have)["model"]
        if not model:
            raise HTTPException(400, "Choose a model first (Settings tab, or the default model in Settings).")
        sess = ensure_session(proj, state, store)
        rt = ctx.runtime(sess["id"])
        if rt.running:
            raise HTTPException(409, "Something is running in this project's Orchestrator: wait for it or stop it first.")
        if sess["model"] != model:
            sess = sessions.update(sess["id"], model=model)
        now_proj = projects.get(proj["id"])
        rt.perms.mode, rt.perms.custom = now_proj["permission_mode"], parse_custom(now_proj["custom_permissions"])
        tctx = ToolContext(project=proj, session_id=sess["id"], agent=DEBUG.agent, perms=rt.perms, db=db, runner=ctx.runner, emit=Sink(Console(store.dir), 9).wrap(rt.emit), request=rt.request_permission,
                           skills=lambda: agentkit.list_skills(proj["path"]), ask=lambda qs: rt.ask(qs, DEBUG.agent, proj["name"]), sandbox=sandbox_for(proj["path"]), replace_existing=True)
        entry_id = uuid.uuid4().hex[:8]
        text = b.text.strip()
        store.say("user", "debug", text, ref=entry_id)
        store.mutate(state, lambda s: s["debug"].append({"id": entry_id, "text": text[:12000], "status": "running", "summary": "", "files": [], "tests": "", "launch": "", "skills": [], "at": int(time.time()), "updated": int(time.time())}))

        async def job():
            try:
                await pipeline_.run_debug(tctx, sessions.get(sess["id"]), store, state, model, entry_id, text)
            except asyncio.CancelledError:
                rt.reject_all()
                store.mutate(state, lambda s: next(d for d in s["debug"] if d["id"] == entry_id).update(status="failed", summary="You stopped it.", updated=int(time.time())))
                await rt.emit({"type": "run_end", "status": "stopped"})
            except Exception:
                pass                                                                         # recorded in the entry

        rt.task = asyncio.create_task(job())
        return {"id": entry_id, "session_id": sess["id"]}

    o.post_debug = post_debug                                                                      # (used by another module of this package)
