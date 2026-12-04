"""The steps of a pipeline (every file the agents wrote, newest first) and going back to a checkpoint: undoing everything after a step, through the permission engine."""
from __future__ import annotations

from fastapi import HTTPException

from ....orchestrator import plancheck, process
from ....toolchain import checkpoints
from ....workspace import eventlog
from ....toolchain.engine import ToolContext


def mount(r, o) -> None:
    ctx, store_of, is_running = o.ctx, o.store_of, o.is_running

    @r.get("/api/orchestrator/{pid}/plan")
    async def plan(pid: int, pipeline: str = "main"):
        """The plan as the planning phases wrote it: requirements with acceptance, trace, planned test cases and write-up, the test cases, and the gaps the plan check reports. Read-only."""
        proj, store = store_of(pid, pipeline)
        return plancheck.summary({n: store.read_doc(n) or "" for n in ("01-srs.md", "02-system-spec.md", "04-lld.md", "06-test-plan.md")})

    @r.get("/api/orchestrator/{pid}/events")
    async def events(pid: int, pipeline: str = "main", after: int = 0, names: str = "", limit: int = 200, tail: bool = False):
        """The pipeline's event log (the same page as `/api/sessions/{sid}/events`, found by project and pipeline)."""
        proj, store = store_of(pid, pipeline)
        sid = o.sid_of(store.load())
        if sid is None:
            return {"events": [], "last_seq": 0, "dropped": 0}
        return eventlog.page(ctx.event_file(sid), after, names, limit, tail, getattr(ctx.runtimes.get(sid), "log", None))

    @r.get("/api/orchestrator/{pid}/process")
    async def process_view(pid: int, pipeline: str = "main"):
        """Per phase of the latest run: the models that answered, the largest prompt against the model's window, what the token trimmer cut, and any switch to a stronger model."""
        proj, store = store_of(pid, pipeline)
        sid = o.sid_of(store.load())
        if sid is None:
            return {"stages": []}
        names = "stage.start,model.request,context.trimmed,model.escalated,fix.round,review.verdict"
        return process.summarize(eventlog.page(ctx.event_file(sid), 0, names, 1000, True)["events"])

    @r.get("/api/orchestrator/{pid}/history")
    async def history(pid: int, pipeline: str = "main", limit: int = 100):
        """The recorded steps of the pipeline's conversation, newest first. Each `id` is a checkpoint: restoring to it keeps that step and undoes everything after it."""
        proj, store = store_of(pid, pipeline)
        state = store.load()
        sid = o.sid_of(state)
        return {"steps": checkpoints.steps(o.db, sid, max(1, min(limit, 500))), "mark": checkpoints.mark(o.db, sid), "running": is_running(store, state)}

    @r.post("/api/orchestrator/{pid}/history/{mark}/restore")
    async def restore(pid: int, mark: int, pipeline: str = "main"):
        """Undo every file change made after checkpoint `mark`. Not while a run is going; each file goes through the permission engine, and a file changed by someone else since is left alone."""
        proj, store = store_of(pid, pipeline)
        state = store.load()
        if is_running(store, state):
            raise HTTPException(409, "A run is in progress: stop it first, then go back to a checkpoint.")
        sid = o.sid_of(state)
        if sid is None:
            raise HTTPException(404, "this pipeline has no history yet")
        if mark < 0 or mark > checkpoints.mark(o.db, sid):
            raise HTTPException(404, "unknown checkpoint")
        rt = ctx.runtime(sid)
        tctx = ToolContext(project={**proj, "path": str(store.root)}, session_id=sid, agent="restore", perms=rt.perms, db=o.db, runner=ctx.runner, emit=rt.emit, request=rt.request_permission, replace_existing=True)
        proj_row = ctx.projects.get(proj["id"])
        rt.perms.mode = proj_row["permission_mode"]
        res = await ctx.tools.revert_since(tctx, mark, f"Go back to checkpoint {mark}")
        store.log(f"restored to checkpoint {mark}: {len(res['restored'])} restored, {len(res['deleted'])} deleted, {len(res['skipped'])} left alone, {len(res['denied'])} denied")
        return {**res, "mark": checkpoints.mark(o.db, sid)}
