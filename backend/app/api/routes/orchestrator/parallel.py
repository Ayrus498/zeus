"""Child pipelines the Orchestrator started and the merge that waits for the owner's approval."""
from __future__ import annotations

import asyncio

from fastapi import HTTPException, Request

from ....orchestrator import children as kids
from ....orchestrator import locks as path_locks
from ...guards import require_local_caller


def mount(r, o) -> None:
    spawner, store_of = o.spawner, o.store_of

    # ------------------------------------------------------------------ children of a pipeline and their merge
    @r.get("/api/orchestrator/{pid}/children")
    async def get_children(pid: int, pipeline: str = "main"):
        """The child pipelines this pipeline spawned (status, write set, lock wait, worktree, branch, result), the limits and the merge step."""
        proj, store = store_of(pid, pipeline)
        lm = path_locks.LockManager(proj["path"])
        return {**spawner.status(store), "locks": {"active": lm.active(), "waiting": lm.waiting()}}

    @r.post("/api/orchestrator/{pid}/merge/approve")
    async def approve_merge(pid: int, request: Request, pipeline: str = "main"):
        """The owner approves the merge step: the children's branches are merged, in the order of the plan, into a new branch `zeus/<pipeline>/merged`. A child whose tests failed is never merged. A conflict
        stops it and lists the files. Nothing is committed to your branch and nothing is pushed."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        m = kids.refresh_merge(store)
        if m.get("status") not in ("ready", "conflict"):
            raise HTTPException(409, {"waiting": "A child is still working: the merge is offered when every child has finished.", "none": "This pipeline has no children to merge.", "done": "The merge is done.", "running": "The merge is running."}.get(m.get("status"), "Nothing to approve."))
        if m.get("status") == "conflict":                                                       # run it again (after the owner resolved the conflict, or a child ran again)
            store.mutate({}, lambda s: s["merge"].update(status="none"))
            m = kids.refresh_merge(store)
        res = await asyncio.to_thread(kids.run_merge, proj["path"], store)
        return {"merge": res, **spawner.status(store)}
