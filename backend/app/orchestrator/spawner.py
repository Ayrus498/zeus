"""Starting, queueing, finishing and recovering child pipelines. The rules are in children.py, locks.py and gitwork.py; this joins them to the running system: the API layer gives it `launch` (start
a stage chain of a pipeline) and the ability to see whether a pipeline's conversation is running."""
from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path
from typing import Awaitable, Callable

from . import children as kids
from . import gitwork, locks
from .state import Store, add_pipeline, list_pipelines

IN_PROGRESS = ("running", "review")


def in_progress(project_path: str, running: Callable[[Store, dict], bool] = lambda s, st: False) -> tuple[str, str] | None:
    """The pipeline of the project that is in progress (a stage runs or waits for approval, or the pipeline was started and is not finished), as (id, name), else None."""
    for pl in list_pipelines(project_path):
        store = Store(project_path, pl["id"])
        st = store.load()
        status = [e["status"] for e in st["stages"].values()]
        started = any(s == "approved" for s in status) and not all(s == "approved" for s in status)
        if running(store, st) or any(s in IN_PROGRESS for s in status) or started:
            return pl["id"], pl["name"]
    return None


class Spawner:
    def __init__(self, launch: Callable[[dict, Store, int], Awaitable[dict]], running: Callable[[Store, dict], bool]):
        self.launch = launch
        self.running = running
        self._guard = asyncio.Lock()

    # ---- the tool the Orchestrator's agent calls
    async def spawn(self, proj: dict, parent: Store, args: dict) -> dict:
        """Start a child pipeline for a part of the request. Returns {"ok", "message", ...}; a refusal names the reason (the agent is told and the owner is told in the conversation)."""
        path = proj["path"]
        state = parent.load()
        try:
            name = str(args.get("name") or "").strip()[:60] or "child"
            request = str(args.get("request") or "").strip()
            if len(request) < 10:
                raise kids.SpawnError("Give the child a complete request: it sees nothing else.")
            write_set = locks.normalize_set(args.get("write_set"))
            kids.check_spawn(path, parent, state)
        except (kids.SpawnError, ValueError) as e:
            kids.log_event(parent, "spawn_refused", reason=str(e)[:300])
            parent.say("system", "note", f"The Orchestrator could not start a child pipeline: {e} It needs you to decide.", status="failed")
            return {"ok": False, "message": f"Refused: {e}"}
        if not state["request_id"]:
            parent.mutate(state, lambda s: s.update(request_id=uuid.uuid4().hex[:12]))
        entry = add_pipeline(path, name, parent=parent.pipeline)
        child = Store(path, entry["id"])
        cs = child.load()
        cs.update(request=request, models=dict(state["models"]), test_command=state["test_command"], auto_proceed=True, parent={"pipeline": parent.pipeline, "request": state["request_id"]},
                  write_set=write_set, request_id=state["request_id"])
        child.save(cs)
        child.say("user", "request", request)
        rec = kids.new_record(entry["id"], entry["name"], state["request_id"], write_set)
        parent.mutate(state, lambda s: s["children"].append(rec))
        kids.log_event(parent, "child_spawned", child=entry["id"], write_set=write_set)
        child.log(f"spawned by {parent.pipeline} with write set {write_set}")
        await self.try_start(proj, parent, entry["id"])
        now = next(c for c in parent.load()["children"] if c["id"] == entry["id"])
        where = f"running{' in its own worktree ' + now['worktree'] if now.get('worktree') else ''}" if now["status"] == "running" else now.get("reason") or now["status"]
        return {"ok": True, "child": entry["id"], "status": now["status"], "message": f"Child pipeline {entry['id']} {where}. Read its outcome with children_status."}

    def status(self, parent: Store) -> dict:
        s = parent.load()
        return {"children": [{k: c.get(k) for k in ("id", "name", "status", "write_set", "waiting_for", "reason", "branch", "worktree", "in_main", "result")} for c in s["children"]], "merge": s["merge"],
                "limits": s["spawn"]}

    # ---- starting a child
    async def try_start(self, proj: dict, parent: Store, child_id: str) -> bool:
        """Start the child when its write set is free (and the caps allow it); else it waits in the queue with the reason. True when it started."""
        async with self._guard:
            path = proj["path"]
            rec = next((c for c in parent.load()["children"] if c["id"] == child_id), None)
            if not rec or rec["status"] not in ("queued",):
                return False
            lm = locks.LockManager(path)
            repo = await asyncio.to_thread(gitwork.is_repo, path)
            caps = parent.load()["spawn"]
            if sum(1 for _, c in kids.project_children(path) if c.get("status") == "running") >= caps["max_running"]:
                kids.update_child(parent, child_id, reason=f"waiting: {caps['max_running']} children are already running in this project")
                return False
            ok, other, why = lm.acquire(child_id, rec["write_set"] if repo else [""])
            if not ok:
                reason = why + ("" if repo else " (this project is not a git repository, so children run one at a time)")
                kids.update_child(parent, child_id, status="queued", waiting_for=other, waiting_on=why, reason=reason)
                kids.log_event(parent, "lock_waiting", child=child_id, waiting_for=other, reason=reason)
                return False
            kids.log_event(parent, "lock_acquired", child=child_id, write_set=rec["write_set"])
            child = Store(path, child_id)
            fields: dict = {"status": "running", "waiting_for": None, "waiting_on": None, "reason": "", "started": int(time.time())}
            try:
                if repo:
                    others = [k for k in lm.active() if k != child_id]
                    base = await asyncio.to_thread(gitwork.snapshot, path, f"Zeus-Agent: base of {child_id}")
                    fields["base"] = base
                    if others:                                                            # another child is active: this one gets its own worktree and branch
                        branch = f"zeus/{parent.pipeline}/{child_id}"
                        wt = Path(path) / ".zeus" / "worktrees" / child_id
                        await asyncio.to_thread(gitwork.add_worktree, path, wt, branch, base)
                        fields.update(branch=branch, worktree=str(wt), in_main=False)
                        cs = child.load()
                        cs["work"] = str(wt)
                        child.save(cs)
                        kids.log_event(parent, "worktree_created", child=child_id, branch=branch, worktree=str(wt))
                    else:
                        fields.update(in_main=True)
                else:
                    fields.update(in_main=True)
                    kids.log_event(parent, "children_sequential", child=child_id, reason="not a git repository: children run one at a time")
                kids.update_child(parent, child_id, **fields)
                child = Store(path, child_id)                                                # (it now knows its worktree)
                await self.launch(proj, child, 1)                                            # (launch works in the child's worktree by itself)
                return True
            except Exception as e:  # noqa: BLE001 - the child failed to start: say why, give the lock back
                lm.release(child_id)
                kids.update_child(parent, child_id, status="failed", reason=f"It could not start: {getattr(e, 'detail', e)}"[:300], finished=int(time.time()))
                kids.log_event(parent, "lock_released", child=child_id, why="could not start")
                kids.refresh_merge(parent)
                return False

    async def pump(self, proj: dict) -> int:
        """Start the queued children whose write sets are free now, oldest first. Returns how many started."""
        started = 0
        queued = sorted(((c["spawned"], pl, c["id"]) for pl, c in kids.project_children(proj["path"]) if c.get("status") == "queued"))
        for _, pl, cid in queued:
            if await self.try_start(proj, Store(proj["path"], pl), cid):
                started += 1
        return started

    # ---- a child's chain ended
    async def finished(self, proj: dict, child: Store) -> None:
        """Called when a child's chain ended: see `_finished`. A fault here must not leave the child "running" for ever, nor its lock held."""
        try:
            await self._finished(proj, child)
        except Exception as e:  # noqa: BLE001
            child.log(f"finishing the child failed: {type(e).__name__}: {e}")
            par = child.load().get("parent")
            if par:
                parent = Store(proj["path"], par["pipeline"])
                kids.update_child(parent, child.pipeline, status="failed", reason=f"Collecting its result failed: {type(e).__name__}: {e}"[:300], finished=int(time.time()))
                locks.LockManager(proj["path"]).release(child.pipeline)
                kids.log_event(parent, "lock_released", child=child.pipeline, why="error")
                kids.refresh_merge(parent)

    async def _finished(self, proj: dict, child: Store) -> None:
        """The child's chain of stages ended (all approved, a stage failed, or it was stopped): record its result, give the lock back, start the ones that waited, and see whether the merge is due."""
        cs = child.load()
        par = cs.get("parent")
        if not par:
            return
        parent = Store(proj["path"], par["pipeline"])
        rec = next((c for c in parent.load()["children"] if c["id"] == child.pipeline), None)
        if not rec or rec["status"] in kids.FINISHED:
            return
        status_list = [e["status"] for e in cs["stages"].values()]
        reasons = [e["reason"] for e in cs["stages"].values() if e["status"] == "failed" and e["reason"]]
        status = "done" if all(s == "approved" for s in status_list) else "stopped" if any("You stopped it" in r for r in reasons) else "failed"
        changed: list[str] = []
        branch = rec.get("branch")
        path = proj["path"]
        try:
            if await asyncio.to_thread(gitwork.is_repo, path) and rec.get("base"):
                scope = [*rec["write_set"], f"{child.docs_rel}/"]
                source = rec["worktree"] if rec.get("worktree") else path                  # the child's files are in its worktree, or in the project folder
                tip = await asyncio.to_thread(gitwork.scope_commit, path, source, scope, f"Zeus-Agent: {child.pipeline} ({status})")
                branch = branch or f"zeus/{par['pipeline']}/{child.pipeline}"
                await asyncio.to_thread(gitwork.set_branch, path, branch, tip)
                changed = await asyncio.to_thread(gitwork.changed_files, path, "HEAD", tip)
        except (gitwork.GitError, OSError) as e:
            kids.log_event(parent, "git_error", child=child.pipeline, error=str(e)[:300])
        rec = {**rec, "branch": branch}
        result = kids.result_object(child, rec, status, changed)
        kids.update_child(parent, child.pipeline, status=status, branch=branch, result=result, finished=int(time.time()), reason="" if status == "done" else (reasons[0] if reasons else result["summary"]))
        locks.LockManager(path).release(child.pipeline)
        kids.log_event(parent, "lock_released", child=child.pipeline, why=status)
        kids.log_event(parent, "child_returned", child=child.pipeline, status=status, branch=branch, changed=len(changed), tests=result["tests"]["passed"])
        parent.say("system", "note", f"Child {child.pipeline} {status}: {result['summary']}", status="approved" if status == "done" else "failed")
        kids.refresh_merge(parent)
        await self.pump(proj)

    # ---- after a restart
    def recover(self, project_path: str) -> list[str]:
        """Release the locks whose holder is gone (the backend was killed) and mark those children, and any child that says it runs but holds no lock, as failed with the reason. Returns their ids."""
        lm = locks.LockManager(project_path)
        gone = set(lm.sweep())
        held = set(lm.active())
        marked: list[str] = []
        for pl in list_pipelines(project_path):
            parent = Store(project_path, pl["id"])
            for c in parent.load()["children"]:
                if c["status"] != "running":
                    continue
                if c["id"] in gone or c["id"] not in held:
                    why = "The backend stopped while this child was working, so its lock was released and the child was marked failed. Run it again if you still need it."
                    kids.update_child(parent, c["id"], status="failed", reason=why, finished=int(time.time()), waiting_for=None)
                    child = Store(project_path, c["id"])
                    cs = child.load()
                    child.mutate(cs, lambda s: [e.update(status="failed", reason=why, attempts=0, updated=int(time.time())) for e in s["stages"].values() if e["status"] == "running"])
                    kids.log_event(parent, "lock_released", child=c["id"], why="stale: " + why[:80])
                    marked.append(c["id"])
                    lm.release(c["id"])
                    kids.refresh_merge(parent)
        return marked
