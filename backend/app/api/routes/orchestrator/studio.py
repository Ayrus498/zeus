"""The studio: every pipeline of every project at a glance, its activity log, and what waits for approval."""
from __future__ import annotations

from pathlib import Path

from ....orchestrator import children as kids
from ....orchestrator import locks as path_locks
from ....orchestrator.runlog import RunLog, build_report
from ....orchestrator.stages import BY_N, STAGES
from ....orchestrator.state import Store, list_pipelines


def mount(r, o) -> None:
    ctx, projects, sid_of, spawner = o.ctx, o.projects, o.sid_of, o.spawner

    CREATING = {"create_file", "edit_file", "delete_file"}

    SHOWN_STEPS = CREATING | {"run_command"}

    def asks_of(state: dict) -> list[dict]:
        """The permission questions a running stage is waiting for you to answer: [{"action", "target"}] (the agent asked to run a command, write a file...)."""
        sid = sid_of(state)
        rt = ctx.runtimes.get(sid) if sid else None
        return [{"id": q.get("id"), "action": q.get("action"), "target": str(q.get("target", ""))[:200]} for _, q in rt.pending.values()] if rt else []

    # ------------------------------------------------------------------ the studio: every pipeline of every project
    def pipeline_cards(only_orchestrator: bool = True) -> list[dict]:
        cards = []
        for p in projects.list("orchestrator" if only_orchestrator else None):
            if p.get("scratch") or not Path(p["path"]).is_dir():
                continue
            for pl in list_pipelines(p["path"]):
                store = Store(p["path"], pl["id"])
                state = store.reconcile(store.load())
                log = RunLog(store.dir)
                events = log.read(state["current_run"]) if state.get("current_run") else []
                rep = build_report(state.get("current_run") or "", events) if events else None
                by_stage = {s["n"]: s for s in (rep["stages"] if rep else [])}
                stages = []
                for s in STAGES:
                    e = state["stages"][str(s.n)]
                    r_ = by_stage.get(s.n, {})
                    stages.append({"n": s.n, "name": s.name, "agent": s.agent, "status": e["status"], "reason": e["reason"], "attempts": e["attempts"], "seconds": r_.get("seconds", 0),
                                   "tool_calls": r_.get("tool_calls", 0), "repair_rounds": r_.get("repair_rounds", 0), "failing_tests": len(r_.get("failing_tests", []))})
                running_n = next((x["n"] for x in stages if x["status"] == "running"), None)
                now_working = None
                if running_n:
                    start = next((e for e in reversed(events) if e["kind"] == "stage_start" and e.get("stage") == running_n), None)
                    last = next((e for e in reversed(events) if e["kind"] == "step" and e.get("stage") == running_n), None)
                    now_working = {"stage": running_n, "agent": (last or start or {}).get("agent") or BY_N[running_n].agent, "model": (last or start or {}).get("model") or "",
                                   "since": start["t"] if start else None, "tool": last.get("tool") if last else None, "args": last.get("args") if last else None, "last_t": last["t"] if last else None}
                lock_now = path_locks.LockManager(p["path"]).waiting().get(pl["id"])
                cards.append({"project": {"id": p["id"], "name": p["name"], "path": p["path"]}, "pipeline": {"id": pl["id"], "name": pl["name"]},
                              "parent": state["parent"], "write_set": state["write_set"], "children": [{k: c.get(k) for k in ("id", "name", "status", "write_set", "waiting_for", "waiting_on", "reason", "branch", "worktree", "in_main")} for c in state["children"]],
                              "merge": state["merge"], "waiting_lock": lock_now, "worktree": str(store.root) if store.root != Path(p["path"]) else None,
                              "permissions": asks_of(state), "request": state["request"][:300], "auto_proceed": state.get("auto_proceed", False), "current_run": state.get("current_run"), "stages": stages,
                              "approved": sum(1 for x in stages if x["status"] == "approved"), "total": len(stages), "review": [x["n"] for x in stages if x["status"] == "review"],
                              "failed": [x["n"] for x in stages if x["status"] == "failed"], "running": now_working, "updated": max([e["t"] for e in events], default=0),
                              "repair_rounds": rep["totals"]["repair_rounds"] if rep else 0, "tool_calls": rep["totals"]["tool_calls"] if rep else 0})
        return cards

    @r.get("/api/orchestrator/studio")
    async def studio():
        """The studio: every pipeline of every Orchestrator project (children with their write sets, locks, worktrees and branches), with its stages, which agent is working now, what waits for approval and what failed."""
        for p in projects.list("orchestrator"):                                               # a queued child whose lock was freed (or after a restart) starts now
            if Path(p["path"]).is_dir() and any(c.get("status") == "queued" for _, c in kids.project_children(p["path"])):
                await spawner.pump(p)
        cards = pipeline_cards()
        return {"pipelines": cards,
                "totals": {"pipelines": len(cards), "running": sum(1 for c in cards if c["running"]), "waiting": sum(len(c["review"]) + len(c["permissions"]) for c in cards), "permissions": sum(len(c["permissions"]) for c in cards), "failed": sum(len(c["failed"]) for c in cards),
                           "done": sum(1 for c in cards if c["approved"] == c["total"]), "approved_stages": sum(c["approved"] for c in cards)}}

    def describe(e: dict) -> str:
        k = e["kind"]
        st = BY_N.get(e.get("stage") or 0)
        sname = st.name if st else ""
        if k == "run_start":
            return f"Run started: {e.get('label') or 'pipeline run'}"
        if k == "stage_start":
            return f"{(e.get('agent') or '').replace('-', ' ')} started working on {sname}" + (f" with {e['model']}" if e.get("model") else "")
        if k == "stage_end":
            return f"{sname} {'is waiting for approval' if e.get('status') == 'review' else e.get('status')}" + (f": {e['reason']}" if e.get("reason") else "")
        if k == "approved":
            return f"{sname} approved" + (" automatically" if e.get("auto") else "")
        if k == "repair":
            return f"Repair round {e.get('round')}: " + (", ".join(e.get("tests") or []) or "tests failed")
        if k == "tests":
            return "Tests passed" if e.get("ok") else f"Tests failed ({len(e.get('failing') or [])} failing)"
        if k == "change":
            return f"Change request: {e.get('text', '')[:120]}"
        if k == "stale":
            return f"{sname} needs doing again"
        if k == "step":
            verb = {"create_file": "created", "edit_file": "edited", "delete_file": "deleted", "run_command": "ran"}.get(e.get("tool"), e.get("tool"))
            return f"{(e.get('agent') or '').replace('-', ' ')} {verb} {e.get('args', '')}" + ("" if e.get("ok", True) else " (failed)")
        return k

    @r.get("/api/orchestrator/studio/activity")
    async def studio_activity(limit: int = 150, creations: bool = False, project: int | None = None, pipeline: str | None = None):
        """What happened, newest first, across every pipeline: stages starting and ending, approvals, repair rounds, test runs and (with creations=true, only those) every file an agent created, edited or deleted."""
        limit = max(1, min(limit, 500))
        items = []
        for p in projects.list("orchestrator"):
            if (project is not None and p["id"] != project) or not Path(p["path"]).is_dir():
                continue
            for pl in list_pipelines(p["path"]):
                if pipeline and pl["id"] != pipeline:
                    continue
                log = RunLog(Store(p["path"], pl["id"]).dir)
                for run in log.list_runs()[:3]:                                                   # the newest runs of each pipeline
                    for e in log.read(run["id"]):
                        k = e["kind"]
                        if k == "step" and e.get("tool") not in SHOWN_STEPS:
                            continue
                        if creations and not (k == "step" and e.get("tool") in CREATING and e.get("ok", True)):
                            continue
                        items.append({"t": e["t"], "project_id": p["id"], "project": p["name"], "pipeline_id": pl["id"], "pipeline": pl["name"], "run": run["id"], "kind": k, "stage": e.get("stage"),
                                      "agent": e.get("agent"), "model": e.get("model"), "tool": e.get("tool"), "path": e.get("args") if k == "step" else None, "ok": e.get("ok"), "text": describe(e)})
        items.sort(key=lambda x: -x["t"])
        return {"events": items[:limit]}

    @r.get("/api/orchestrator/pending")
    async def pending():
        """Which projects have documents waiting for approval: {"projects": {"<id>": {"review": [stage numbers, over all its pipelines], "running": bool, "pipelines": {"<id>": {"review": [...], "running": bool}}}}}
        (only projects with a pipeline). The pages show a yellow exclamation mark next to those projects."""
        out = {}
        for p in projects.list():
            if p.get("scratch") or not (Path(p["path"]) / ".zeus" / "orchestrator").is_dir():
                continue
            per, review, running, perms = {}, [], False, 0
            for pl in list_pipelines(p["path"]):
                store = Store(p["path"], pl["id"])
                if not store.file.is_file():
                    continue
                state = store.reconcile(store.load())
                rv = [s.n for s in STAGES if state["stages"][str(s.n)]["status"] == "review"]
                sid = sid_of(state)
                run_ = bool(sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running)
                asks = asks_of(state)
                per[pl["id"]] = {"review": rv, "running": run_, "permissions": len(asks)}
                review += rv
                perms += len(asks)
                running = running or run_
            if per:
                out[str(p["id"])] = {"review": review, "running": running, "permissions": perms, "pipelines": per}
        return {"projects": out}
