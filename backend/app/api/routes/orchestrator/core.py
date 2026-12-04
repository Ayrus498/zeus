"""The shared parts of the Orchestrator's API: how a project and its pipeline are found, the view of a pipeline, models per phase, the sandbox, and running a phase (`launch`). The route modules in this
package take what they need from the namespace `build(ctx)` returns."""
from __future__ import annotations

from types import SimpleNamespace

import asyncio
import os
from pathlib import Path
import signal
import subprocess
import time

from fastapi import HTTPException

from ....orchestrator import modelchoice
from ....orchestrator.console import Console, Sink
from ....orchestrator.pipeline import Pipeline
from ....orchestrator.runlog import RunLog
from ....orchestrator.spawner import Spawner
from ....orchestrator.stages import BY_N, DEFAULT_CODER
from ....orchestrator.state import MAIN, Store, approve_stage, can_run, list_pipelines
from ....toolchain import sandbox as sbx
from ....toolchain.engine import ToolContext
from ....toolchain.permissions import parse_custom
from ....workspace import agentkit


def build(ctx) -> SimpleNamespace:
    db, projects, sessions = ctx.db, ctx.projects, ctx.sessions
    pipeline = Pipeline(ctx.agent)
    pipeline_ = pipeline

    def sandbox_for(path: str) -> sbx.Sandbox | None:
        """The sandbox the Orchestrator's commands run in (tests, builds, Launch, scripts), or None when the owner switched it off (Settings, or ZEUS_SANDBOX=off): then the gated runner is used, as in a chat."""
        backend = sbx.backend_from(db.get_setting("sandbox"))
        if backend != "bwrap":
            return None
        try:
            mem = int(os.environ.get("ZEUS_SANDBOX_MEMORY_MB", "6144"))                        # (a limit on the address space of one command; Node and Java may need more)
        except ValueError:
            mem = 6144
        return sbx.Sandbox(path, backend="bwrap", memory_mb=max(512, mem))

    def is_running(store: Store, state: dict) -> bool:
        sid = state.get("session_uid") and sessions.by_uid(state["session_uid"])
        sid = sid["id"] if sid else state.get("session_id")
        rt = ctx.runtimes.get(sid) if sid else None
        return bool(rt and rt.running)

    def store_of(pid: int, pipeline: str = "main") -> tuple[dict, Store]:
        proj = ctx.proj_or_404(pid)
        if proj["scratch"]:
            raise HTTPException(400, "The Orchestrator works in a project folder. Open or create a project first.")
        if pipeline not in {p["id"] for p in list_pipelines(proj["path"])}:
            raise HTTPException(404, "unknown pipeline")
        return proj, Store(proj["path"], pipeline)

    def stage_or_404(n: int):
        if n not in BY_N:
            raise HTTPException(404, "unknown stage")
        return BY_N[n]

    async def installed() -> set[str]:
        """The installed models; also refreshes the recommended model of each phase (kept for 30 s, and again when the installed models change)."""
        try:
            names = {m["name"] for m in await ctx.ollama.list_models()}
        except Exception:  # noqa: BLE001 - Ollama may be down: the page still opens
            return set()
        if names != best["names"] or time.monotonic() - best["at"] > 30:
            try:
                profiles, gpu, ram = await ctx.auto.gather()
                best["map"] = modelchoice.recommend(profiles, gpu, ram)
            except Exception:  # noqa: BLE001 - without hardware or model details the old rules below still give an answer
                best["map"] = {}
            best["names"], best["at"] = frozenset(names), time.monotonic()
        return names

    def recommended_for(role: str, have: set[str]) -> tuple[str | None, str]:
        """(model, why) Zeus-Agent chooses for the phase: the best installed one for its job; if that could not be worked out, the coder it knows, else the default model of Settings."""
        r = best["map"].get(role)
        if r and (not have or r["model"] in have):
            return r["model"], r["why"]
        if role in ("coding", "review") and DEFAULT_CODER in have:
            return DEFAULT_CODER, "the coding model Zeus-Agent knows best"
        return db.get_setting("default_model") or None, "the default model of Settings"

    def chosen_for(state: dict, role: str, have: set[str]) -> str | None:
        """The model you switched the phase to, while it is installed (review follows your coding choice: it repairs code); None when Zeus-Agent chooses."""
        chosen = state["models"].get(role) or (state["models"].get("coding") if role == "review" else None)
        return chosen if chosen and (not have or chosen in have) else None

    def model_for(state: dict, role: str, have: set[str]) -> str | None:
        """The model of a phase: the one you switched it to, else the one Zeus-Agent recommends."""
        return chosen_for(state, role, have) or recommended_for(role, have)[0]

    def sid_of(state: dict) -> int | None:
        """The database id of a pipeline's conversation. The pipeline remembers the conversation by its own id (`session_uid`, the same in every Zeus-Agent), the counting number only on
        this computer: a folder that was copied from another one still finds its conversation."""
        uid = state.get("session_uid")
        if uid:
            row = sessions.by_uid(uid)
            return row["id"] if row else None
        return state.get("session_id")

    def ensure_session(proj: dict, state: dict, store: Store) -> dict:
        s = sessions.get(state["session_id"]) if state.get("session_id") else None
        if s and s["project_id"] != proj["id"]:
            s = None
        if not s and state.get("session_uid"):                                                    # this folder came from another Zeus-Agent: its conversation is found by its own id
            s = sessions.by_uid(state["session_uid"])
            if s and s["project_id"] != proj["id"]:
                s = None
        if not s:
            title = "Orchestrator" if store.pipeline == MAIN else "Orchestrator: " + next((x["name"] for x in list_pipelines(proj["path"]) if x["id"] == store.pipeline), store.pipeline)
            s = sessions.create(proj["id"], title, None, scope="orchestrator")
        if state.get("session_id") != s["id"] or state.get("session_uid") != s["uid"]:
            state["session_id"], state["session_uid"] = s["id"], s["uid"]
            store.save(state)
        return s

    async def launch(proj: dict, store: Store, n: int, feedback: str = "") -> dict:
        """Start stage n in the background (HTTPException when it may not start). With auto proceed on, each stage that finishes is approved and the next one starts, until
        the last stage, a failure, a denied permission, the step cap or a stop; with it off the chain ends at the first document waiting for approval."""
        st = stage_or_404(n)
        state = store.reconcile(store.load())
        if n == 1 and not state["request"]:
            raise HTTPException(400, "Describe what to build first (the request).")
        why = can_run(state, n, manual=True)                                                  # (you asked: a stage that failed before can always be tried again)
        if why:
            raise HTTPException(409, why)
        have = await installed()
        model = model_for(state, st.role, have)
        if not model and n != 7:
            raise HTTPException(400, "Choose a model for this stage first (Models, or the default model in Settings).")
        if n == 1 and state["stages"]["1"]["status"] in ("pending", "failed"):
            store.mutate(state, lambda x: x.update(current_run=None))                          # a fresh pass through the pipeline is a new run
        sess = ensure_session(proj, state, store)
        rt = ctx.runtime(sess["id"])
        if rt.running:
            raise HTTPException(409, "Another run is in progress in this project's Orchestrator.")
        if model and sess["model"] != model:
            sess = sessions.update(sess["id"], model=model)
        rt.perms.mode, rt.perms.custom = proj["permission_mode"], parse_custom(proj["custom_permissions"])
        home_proj = proj                                                                          # (the project's own folder: skills, state, locks live there)
        if store.root != Path(proj["path"]):                                                      # a child with its own worktree works there: its tools, tests and documents are in it
            proj = {**proj, "path": str(store.root)}
        ws = state.get("write_set") or None                                                      # a child pipeline: only its write set (and its own documents) may be written
        tctx = ToolContext(project=proj, session_id=sess["id"], agent=st.agent, perms=rt.perms, db=db, runner=ctx.runner, emit=Sink(Console(store.dir), n).wrap(rt.emit), request=rt.request_permission,
                           skills=lambda: agentkit.list_skills(home_proj["path"]),              # the stages use the same skills as a chat (chosen from the stage's request)
                           ask=lambda qs: rt.ask(qs, st.agent, proj["name"]),                    # clarify: the design stages can ask you what the request leaves open
                           write_set=[*ws, f"{store.docs_rel}/"] if ws is not None and state.get("parent") else None, sandbox=sandbox_for(proj["path"]), replace_existing=True,
                           spawn=lambda a: spawner.spawn(home_proj, store, a), children=lambda: spawner.status(store))

        async def job():
            cur, cur_model, fb = n, model or "", feedback
            try:
                while True:
                    now_proj = projects.get(proj["id"])                                               # the permission level can be changed while the pipeline runs: each stage uses the current one
                    rt.perms.mode, rt.perms.custom = now_proj["permission_mode"], parse_custom(now_proj["custom_permissions"])
                    state = store.reconcile(store.load())
                    entry = await pipeline.run_stage(tctx, sessions.get(sess["id"]), store, state, cur, fb, cur_model)
                    fb = ""
                    state = store.load()
                    if entry["status"] != "review" or not state["auto_proceed"]:
                        break
                    approve_stage(store, state, cur, auto=True)
                    await rt.emit({"type": "orchestrator", "stage": cur, "status": "approved", "reason": ""})
                    if cur >= 7:
                        break
                    cur += 1
                    nxt = BY_N[cur]
                    if state["stages"][str(cur)]["status"] not in ("pending", "stale", "failed") or can_run(state, cur):
                        break
                    cur_model = model_for(state, nxt.role, await installed()) or ""
                    if not cur_model and cur != 7:
                        store.log(f"auto proceed stopped before {BY_N[cur].name}: no model chosen")
                        break
                    if cur_model and sessions.get(sess["id"])["model"] != cur_model:
                        sessions.update(sess["id"], model=cur_model)
            except asyncio.CancelledError:
                rt.reject_all()
                store.mutate(state, lambda x: x["stages"][str(cur)].update(status="failed", reason="You stopped it.", attempts=0, updated=int(time.time())))          # (attempts=0: a stopped stage is not a failing one; Retry starts it fresh)
                if state.get("current_run"):
                    RunLog(store.dir).append(state["current_run"], "stage_end", stage=cur, status="failed", reason="You stopped it.", ms=0, model=cur_model)
                store.log(f"{BY_N[cur].name}: stopped by the user")
                await rt.emit({"type": "run_end", "status": "stopped"})
                await rt.emit({"type": "orchestrator", "stage": cur, "status": "failed", "reason": "You stopped it."})
            except Exception:
                pass                                                                  # the stage recorded its failure and the run reported the error

        rt.task = asyncio.create_task(job())
        if state.get("parent"):                                                                  # a child: when its chain ends, its result goes to the parent and its lock is given back
            rt.task.add_done_callback(lambda _t: asyncio.ensure_future(spawner.finished(home_proj, store)))
        return {"session_id": sess["id"], "stage": n}

    def stop_launch(key: str) -> bool:
        info = ctx.launches.pop(key, None)
        if not info:
            return False
        if info.get("publisher"):
            asyncio.ensure_future(info["publisher"].stop())
        if info.get("plan"):
            info["plan"].cleanup()
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(info["proc"].pid, sig)
            except (ProcessLookupError, PermissionError, OSError):
                break
            try:
                info["proc"].wait(timeout=3)
                break
            except subprocess.TimeoutExpired:
                continue
        return True

    db, projects, sessions = ctx.db, ctx.projects, ctx.sessions

    pipeline = Pipeline(ctx.agent)

    pipeline_ = pipeline                                                                  # (some handlers take a `pipeline` argument: the pipeline's id)

    spawner = Spawner(lambda proj, store, n: launch(proj, store, n), is_running)                # (launch is defined below: it is looked up when a child starts)

    for _p in projects.list("orchestrator"):                                                     # a restart: locks whose holder is gone are released, their children marked failed
        try:
            if Path(_p["path"]).is_dir():
                spawner.recover(_p["path"])
        except Exception:  # noqa: BLE001 - a damaged project folder must not stop the app from starting
            pass

    best: dict = {"at": 0.0, "names": frozenset(), "map": {}}                              # the model each phase uses unless you chose another (see orchestrator/modelchoice.py)

    async def stronger(role: str, current: str) -> str | None:
        """A clearly stronger installed model for a phase whose fix rounds keep failing the same way (None: nothing better fits this computer)."""
        profiles, gpu, ram = await ctx.auto.gather()
        p = modelchoice.stronger(profiles, current, role, gpu, ram)
        return p.name if p else None

    pipeline.escalate = stronger

    probe = sbx.Sandbox(".")                                                                  # (remembers for a minute whether a sandbox can be made here)

    return SimpleNamespace(best=best, chosen_for=chosen_for, ctx=ctx, db=db, ensure_session=ensure_session, installed=installed, is_running=is_running, launch=launch, model_for=model_for, pipeline=pipeline, pipeline_=pipeline_, probe=probe, projects=projects, recommended_for=recommended_for, sandbox_for=sandbox_for, sessions=sessions, sid_of=sid_of, spawner=spawner, stage_or_404=stage_or_404, stop_launch=stop_launch, store_of=store_of)
