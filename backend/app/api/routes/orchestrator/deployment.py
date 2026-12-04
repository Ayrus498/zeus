"""Deployment: prepare it with an agent and the deployment skill, then run its command."""
from __future__ import annotations

import asyncio
from pathlib import Path
import time

from fastapi import HTTPException, Request

from ....orchestrator import testcmd
from ....orchestrator import launch as launcher
from ....orchestrator.console import Console, Sink
from ....orchestrator.stages import DEPLOY, STAGES
from ....orchestrator.state import Store
from ....system import fileops
from ....toolchain.engine import ToolContext
from ....toolchain.permissions import parse_custom
from ....toolchain.permissions import classify_command
from ....workspace import agentkit
from ...guards import require_local_caller
from ...schemas import OrchDeploySet


def mount(r, o) -> None:
    ctx, db, ensure_session, installed, model_for, pipeline_, projects, sessions, sid_of, store_of = o.ctx, o.db, o.ensure_session, o.installed, o.model_for, o.pipeline_, o.projects, o.sessions, o.sid_of, o.store_of

    # ------------------------------------------------------------------ Deploy: prepare the deployment with an agent (and the deployment skill), then run the deploy command
    def deploy_view(proj: dict, store: Store, have: set[str]) -> dict:
        state = store.load()
        open_stages = [s.n for s in STAGES if state["stages"][str(s.n)]["status"] != "approved"]
        d = state["deploy"]
        sid = sid_of(state)
        rt = ctx.runtimes.get(sid) if sid else None
        doc = store.read_doc(DEPLOY.doc)
        return {"ready": not open_stages, "blocked": None if not open_stages else f"Deployment can be prepared when every stage is approved ({len(open_stages)} left).", **d,
                "running": d["status"] == "running" and bool(rt and rt.running), "doc": f"{store.docs_rel}/{DEPLOY.doc}" if doc is not None else None, "files": testcmd.deploy_files(Path(proj["path"])),
                "model": model_for(state, DEPLOY.role, have), "command": d.get("command") or testcmd.deploy_command(Path(proj["path"]), doc) or ""}

    @r.get("/api/orchestrator/{pid}/deploy")
    async def get_deploy(pid: int, pipeline: str = "main"):
        """Where deployment stands: whether it can be prepared (every stage approved), the files and document made, and the command that deploys."""
        proj, store = store_of(pid, pipeline)
        return deploy_view(proj, store, await installed())

    @r.post("/api/orchestrator/{pid}/deploy/prepare")
    async def prepare_deploy(pid: int, request: Request, pipeline: str = "main"):
        """An agent with the deployment skill prepares the deployment: Dockerfile, compose file, environment example, docs/deployment.md, and the deploy command in it. It writes files, so it asks
        permission like any stage."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        state = store.reconcile(store.load())
        have = await installed()
        v = deploy_view(proj, store, have)
        if not v["ready"]:
            raise HTTPException(409, v["blocked"])
        model = v["model"]
        if not model:
            raise HTTPException(400, "Choose a model first (Settings tab, or the default model in Settings).")
        sess = ensure_session(proj, state, store)
        rt = ctx.runtime(sess["id"])
        if rt.running:
            raise HTTPException(409, "Another run is in progress in this project's Orchestrator.")
        if sess["model"] != model:
            sess = sessions.update(sess["id"], model=model)
        now_proj = projects.get(proj["id"])
        rt.perms.mode, rt.perms.custom = now_proj["permission_mode"], parse_custom(now_proj["custom_permissions"])
        tctx = ToolContext(project=proj, session_id=sess["id"], agent=DEPLOY.agent, perms=rt.perms, db=db, runner=ctx.runner, emit=Sink(Console(store.dir), 8).wrap(rt.emit), request=rt.request_permission,
                           skills=lambda: agentkit.list_skills(proj["path"]))

        async def job():
            try:
                await pipeline_.run_deploy(tctx, sessions.get(sess["id"]), store, state, model)
            except asyncio.CancelledError:
                rt.reject_all()
                store.mutate(state, lambda s: s["deploy"].update(status="failed", reason="You stopped it.", updated=int(time.time())))
                await rt.emit({"type": "run_end", "status": "stopped"})
                await rt.emit({"type": "orchestrator", "stage": 8, "status": "failed", "reason": "You stopped it."})
            except Exception:
                pass                                                                         # recorded in the deploy entry; the run reported the error

        store.mutate(state, lambda s: s["deploy"].update(status="running", reason="", updated=int(time.time())))
        rt.task = asyncio.create_task(job())
        return {"session_id": sess["id"], "stage": 8}

    @r.put("/api/orchestrator/{pid}/deploy")
    async def set_deploy(pid: int, b: OrchDeploySet, request: Request, pipeline: str = "main"):
        """Change the command that deploys the project."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        cmd = " ".join(b.command.split())
        if classify_command(cmd) == "blocked":
            raise HTTPException(400, "That command is never allowed (sudo, rm -rf /, curl | sh...).")
        store.mutate(store.load(), lambda s: s["deploy"].update(command=cmd))
        return deploy_view(proj, store, await installed())

    @r.post("/api/orchestrator/{pid}/deploy/run")
    async def run_deploy(pid: int, request: Request, pipeline: str = "main"):
        """Deploy: run the deploy command in a terminal window, from the project folder, so you see what it does and it stays open when it ends. It is your click; commands that are never allowed are
        refused."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        v = deploy_view(proj, store, await installed())
        if not v["ready"]:
            raise HTTPException(409, v["blocked"])
        cmd = v["command"]
        if not cmd:
            raise HTTPException(409, "There is no deploy command yet: prepare the deployment first, or set the command.")
        if classify_command(cmd) == "blocked":
            raise HTTPException(400, "That command is never allowed (sudo, rm -rf /, curl | sh...).")
        gone = launcher.missing_file(Path(proj["path"]), cmd)
        if gone:
            raise HTTPException(400, f"{gone} was not found, so there is nothing to run. Change the deploy command.")
        try:
            term = await asyncio.to_thread(fileops.open_terminal, proj["path"], cmd)
        except RuntimeError as e:
            raise HTTPException(501, str(e))
        store.log(f"deploy started in {term}: {cmd}")
        return {"ok": True, "terminal": term, "command": cmd}
