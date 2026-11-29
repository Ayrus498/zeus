"""The Orchestrator: a project's staged development pipeline. State and approvals live in <project>/.zeus/orchestrator/state.json, the documents in
<project>/docs/. A stage runs as a normal agent run in the project's "Orchestrator" conversation, so its progress streams over the usual session WebSocket."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from ..guards import require_local_caller

from ...orchestrator.pipeline import Pipeline, detect_test_command
from ...orchestrator.runlog import RUN_ID, RunLog, build_report, report_markdown, stage_timeline
from ...orchestrator.stages import BY_N, DEFAULT_CODER, ROLES, STAGES, suggest_from_stage
from ...orchestrator.state import MAIN, Store, add_pipeline, approve_stage, can_run, list_pipelines, remove_pipeline, sha
from ...toolchain.engine import ToolContext
from ...toolchain.permissions import parse_custom
from ...workspace.projects import ProjectError
from ..schemas import OrchChange, OrchDoc, OrchPipeline, OrchProject, OrchRun, OrchSetup, OrchWorkspace


def router(ctx) -> APIRouter:
    r = APIRouter()
    db, projects, sessions = ctx.db, ctx.projects, ctx.sessions
    pipeline = Pipeline(ctx.agent)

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
        try:
            return {m["name"] for m in await ctx.ollama.list_models()}
        except Exception:  # noqa: BLE001 - Ollama may be down: the page still opens
            return set()

    def model_for(state: dict, role: str, have: set[str]) -> str | None:
        """The model of a role: the user's choice; else for coding and review the default coder when it is installed; else the default model of Settings."""
        chosen = state["models"].get(role) or state["models"].get("coding")
        if chosen:
            return chosen
        if role in ("coding", "review") and DEFAULT_CODER in have:
            return DEFAULT_CODER
        return db.get_setting("default_model") or None

    def view(proj: dict, store: Store, state: dict, have: set[str]) -> dict:
        state = store.reconcile(state)
        sid = state.get("session_id")
        rt = ctx.runtimes.get(sid) if sid else None
        out = []
        for s in STAGES:
            e = state["stages"][str(s.n)]
            text = store.read_doc(s.doc)
            out.append({"n": s.n, "key": s.key, "name": s.name, "agent": s.agent, "role": s.role, "doc": s.doc, "exists": text is not None, "chars": len(text or ""),
                        "model": model_for(state, s.role, have), "blocked": can_run(state, s.n), **e})
        return {"project": {"id": proj["id"], "name": proj["name"], "path": proj["path"]}, "pipeline": next((x for x in list_pipelines(proj["path"]) if x["id"] == store.pipeline), {"id": store.pipeline, "name": store.pipeline}),
                "pipelines": list_pipelines(proj["path"]), "request": state["request"], "session_id": sid, "running": bool(rt and rt.running),
                "models": state["models"], "roles": list(ROLES), "default_coder": DEFAULT_CODER, "default_coder_installed": DEFAULT_CODER in have, "current_run": state.get("current_run"), "auto_proceed": state.get("auto_proceed", False), "test_command": state["test_command"], "detected_test_command": detect_test_command(store.root),
                "stages": out, "changes": state["changes"][-10:], "changelog": store.read_doc("CHANGELOG.md") is not None}

    def ensure_session(proj: dict, state: dict, store: Store) -> dict:
        s = sessions.get(state["session_id"]) if state.get("session_id") else None
        if not s or s["project_id"] != proj["id"]:
            title = "Orchestrator" if store.pipeline == MAIN else "Orchestrator: " + next((x["name"] for x in list_pipelines(proj["path"]) if x["id"] == store.pipeline), store.pipeline)
            s = sessions.create(proj["id"], title, None)
            state["session_id"] = s["id"]
            store.save(state)
        return s

    # ------------------------------------------------------------------ workspace folders and the two kinds of project
    def workspaces() -> list[str]:
        """The workspace folders (where Orchestrator projects live), in the order they were added; folders that no longer exist are left out."""
        try:
            raw = json.loads(db.get_setting("orchestrator_workspaces") or "[]")
        except ValueError:
            raw = []
        items = [w for w in raw if isinstance(w, str)]
        legacy = db.get_setting("orchestrator_workspace")                                          # (from before there could be several)
        if legacy and legacy not in items:
            items.append(legacy)
        return [w for w in items if Path(w).is_dir()]

    def save_workspaces(items: list[str]) -> None:
        db.set_setting("orchestrator_workspaces", json.dumps(items))
        db.set_setting("orchestrator_workspace", items[0] if items else "")
        ctx.zfiles.write_home()

    def workspace_of(path: str, ws: list[str] | None = None) -> str | None:
        """The workspace folder a path is below (not the workspace itself), or None."""
        for w in ws if ws is not None else workspaces():
            if projects.inside(path, w) and Path(path).resolve() != Path(w).resolve():
                return w
        return None

    def listing() -> dict:
        ws = workspaces()
        orch = projects.list("orchestrator")
        for p in orch:
            p["workspace"] = workspace_of(p["path"], ws)
            p["pipelines"] = list_pipelines(p["path"])
        candidates = []
        for p in projects.list("chat"):
            w = workspace_of(p["path"], ws)
            if w:
                candidates.append({**p, "workspace": w})
        return {"workspace": ws[0] if ws else None, "workspaces": ws, "projects": orch, "candidates": candidates}

    @r.get("/api/orchestrator/workspace")
    async def get_workspace():
        """The workspace folders (where the Orchestrator's projects live) with the Orchestrator projects (and their pipelines) and the normal projects below a workspace that could be added."""
        return listing()

    @r.put("/api/orchestrator/workspace")
    async def add_workspace(b: OrchWorkspace, request: Request):
        """Add a workspace folder (there can be several, each with its own projects and pipelines)."""
        require_local_caller(request)
        p = Path(b.path).expanduser()
        if not p.is_absolute() or not p.is_dir():
            raise HTTPException(400, f"not a folder: {b.path}")
        if not os.access(p, os.W_OK | os.R_OK):
            raise HTTPException(400, f"no read and write access to {p}")
        if projects.is_scratch(str(p)):
            raise HTTPException(400, "choose a folder of your own")
        real = str(p.resolve())
        items = workspaces()
        if real not in items:
            items.append(real)
            save_workspaces(items)
        return listing()

    @r.delete("/api/orchestrator/workspace")
    async def remove_workspace(path: str, request: Request):
        """Forget a workspace folder. Its projects stay Orchestrator projects (and its files are untouched); they are listed as outside any workspace until it is added again."""
        require_local_caller(request)
        items = [w for w in workspaces() if w != str(Path(path).resolve())]
        save_workspaces(items)
        return listing()

    @r.post("/api/orchestrator/projects")
    async def add_orchestrator_project(b: OrchProject, request: Request):
        """A new Orchestrator project: a new folder in a workspace (`name`; `workspace` picks which, the first by default), or an existing folder inside a workspace (`path`)."""
        require_local_caller(request)
        ws = workspaces()
        if not ws:
            raise HTTPException(409, "Choose a workspace folder for the Orchestrator first.")
        try:
            if b.name:
                w = str(Path(b.workspace).resolve()) if b.workspace else ws[0]
                if w not in ws:
                    raise HTTPException(400, f"{b.workspace} is not one of the workspace folders.")
                p = projects.create(w, b.name.strip(), "orchestrator")
            elif b.path:
                if not workspace_of(b.path, ws):
                    raise HTTPException(400, "Orchestrator projects live inside a workspace folder (" + ", ".join(ws) + "). Choose a folder below one of them.")
                p = projects.add(b.path, "orchestrator")
                if p["kind"] != "orchestrator":                                                   # it was a normal project: this is the same as adopting it
                    projects.set_kind(p["id"], "orchestrator")
                    p = projects.get(p["id"])
            else:
                raise HTTPException(400, "Give a name for a new project or a folder to open.")
        except ProjectError as e:
            raise HTTPException(400, str(e))
        ctx.zfiles.restore_project(p)
        ctx.zfiles.write_home()
        return {"project": p, **listing()}

    @r.post("/api/orchestrator/projects/{pid}/adopt")
    async def adopt(pid: int, request: Request):
        """A normal project becomes an Orchestrator project. Only a project below a workspace folder can; it then leaves the normal project list."""
        require_local_caller(request)
        proj = ctx.proj_or_404(pid)
        ws = workspaces()
        if proj["scratch"]:
            raise HTTPException(400, "A chat without a folder is not a project.")
        if not ws:
            raise HTTPException(409, "Choose a workspace folder for the Orchestrator first.")
        if not workspace_of(proj["path"], ws):
            raise HTTPException(409, f"{proj['name']} is not below a workspace folder ({', '.join(ws)}), so it cannot become an Orchestrator project.")
        projects.set_kind(pid, "orchestrator")
        ctx.zfiles.write_home()
        return listing()

    def any_running(path: str) -> bool:
        for pl in list_pipelines(path):
            sid = Store(path, pl["id"]).load().get("session_id")
            if sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running:
                return True
        return False

    @r.post("/api/orchestrator/projects/{pid}/release")
    async def release(pid: int, request: Request):
        """An Orchestrator project goes back to the normal projects (its documents and pipeline state stay in the folder)."""
        require_local_caller(request)
        proj = ctx.proj_or_404(pid)
        if any_running(proj["path"]):
            raise HTTPException(409, "A stage is running; wait for it to finish or stop it first.")
        projects.set_kind(pid, "chat")
        ctx.zfiles.write_home()
        return listing()

    # ------------------------------------------------------------------ pipelines of a project
    @r.get("/api/orchestrator/{pid}/pipelines")
    async def get_pipelines(pid: int):
        proj = ctx.proj_or_404(pid)
        return {"pipelines": list_pipelines(proj["path"])}

    @r.post("/api/orchestrator/{pid}/pipelines")
    async def create_pipeline(pid: int, b: OrchPipeline):
        """Another pipeline in the same project: its own request, stages, approvals, documents (docs/<id>/), state and run logs. The code in src/ and tests/ is shared."""
        proj = ctx.proj_or_404(pid)
        if proj["scratch"]:
            raise HTTPException(400, "The Orchestrator works in a project folder.")
        if len(list_pipelines(proj["path"])) >= 12:
            raise HTTPException(409, "A project can have at most 12 pipelines.")
        entry = add_pipeline(proj["path"], b.name)
        store = Store(proj["path"], entry["id"])
        store.save(store.load())
        store.log(f"pipeline {entry['id']} created ({entry['name']})")
        return {"pipeline": entry, "pipelines": list_pipelines(proj["path"])}

    @r.delete("/api/orchestrator/{pid}/pipelines/{plid}")
    async def delete_pipeline(pid: int, plid: str):
        """Forget a pipeline (its state and logs; its documents stay in docs/<id>/). Not the main one, and not while it is running."""
        proj = ctx.proj_or_404(pid)
        if plid == MAIN:
            raise HTTPException(400, "The main pipeline cannot be removed.")
        if plid not in {p["id"] for p in list_pipelines(proj["path"])}:
            raise HTTPException(404, "unknown pipeline")
        sid = Store(proj["path"], plid).load().get("session_id")
        if sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running:
            raise HTTPException(409, "A stage is running; wait for it to finish or stop it first.")
        remove_pipeline(proj["path"], plid)
        return {"pipelines": list_pipelines(proj["path"])}

    # ------------------------------------------------------------------ the studio: every pipeline of every workspace
    def pipeline_cards(only_orchestrator: bool = True) -> list[dict]:
        cards = []
        ws = workspaces()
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
                cards.append({"project": {"id": p["id"], "name": p["name"], "path": p["path"]}, "workspace": workspace_of(p["path"], ws), "pipeline": {"id": pl["id"], "name": pl["name"]},
                              "request": state["request"][:300], "auto_proceed": state.get("auto_proceed", False), "current_run": state.get("current_run"), "stages": stages,
                              "approved": sum(1 for x in stages if x["status"] == "approved"), "total": len(stages), "review": [x["n"] for x in stages if x["status"] == "review"],
                              "failed": [x["n"] for x in stages if x["status"] == "failed"], "running": now_working, "updated": max([e["t"] for e in events], default=0),
                              "repair_rounds": rep["totals"]["repair_rounds"] if rep else 0, "tool_calls": rep["totals"]["tool_calls"] if rep else 0})
        return cards

    @r.get("/api/orchestrator/studio")
    async def studio():
        """The studio: every pipeline of every Orchestrator project in every workspace, with its stages, which agent is working now, what waits for approval and what failed."""
        cards = pipeline_cards()
        return {"workspaces": workspaces(), "pipelines": cards,
                "totals": {"pipelines": len(cards), "running": sum(1 for c in cards if c["running"]), "waiting": sum(len(c["review"]) for c in cards), "failed": sum(len(c["failed"]) for c in cards),
                           "done": sum(1 for c in cards if c["approved"] == c["total"]), "approved_stages": sum(c["approved"] for c in cards)}}

    CREATING = {"create_file", "edit_file", "delete_file"}
    SHOWN_STEPS = CREATING | {"run_command"}

    def describe(e: dict) -> str:
        k = e["kind"]
        st = BY_N.get(e.get("stage") or 0)
        sname = f"stage {e['stage']} ({st.name})" if st else ""
        if k == "run_start":
            return f"Run started: {e.get('label') or 'pipeline run'}"
        if k == "stage_start":
            return f"{(e.get('agent') or '').replace('-', ' ')} started {sname}" + (f" with {e['model']}" if e.get("model") else "")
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
            per, review, running = {}, [], False
            for pl in list_pipelines(p["path"]):
                store = Store(p["path"], pl["id"])
                if not store.file.is_file():
                    continue
                state = store.reconcile(store.load())
                rv = [s.n for s in STAGES if state["stages"][str(s.n)]["status"] == "review"]
                sid = state.get("session_id")
                run_ = bool(sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running)
                per[pl["id"]] = {"review": rv, "running": run_}
                review += rv
                running = running or run_
            if per:
                out[str(p["id"])] = {"review": review, "running": running, "pipelines": per}
        return {"projects": out}

    @r.get("/api/orchestrator/{pid}")
    async def get_orchestrator(pid: int, pipeline: str = "main"):
        proj, store = store_of(pid, pipeline)
        return view(proj, store, store.load(), await installed())

    @r.put("/api/orchestrator/{pid}/setup")
    async def setup(pid: int, b: OrchSetup, pipeline: str = "main"):
        proj, store = store_of(pid, pipeline)
        state = store.load()
        if b.request is not None:
            state["request"] = b.request.strip()
        if b.models is not None:
            bad = [k for k in b.models if k not in ROLES]
            if bad:
                raise HTTPException(400, f"unknown role {bad[0]}: use {', '.join(ROLES)}")
            state["models"] = {k: v.strip() for k, v in b.models.items() if v.strip()}
        if b.test_command is not None:
            state["test_command"] = b.test_command.strip()
        if any(v is not None for v in (b.request, b.models, b.test_command)):                # you changed what the stages depend on: failed stages get their attempts back
            for e in state["stages"].values():
                if e["status"] == "failed":
                    e["attempts"] = 0
        turned_on = b.auto_proceed is True and not state["auto_proceed"]
        if b.auto_proceed is not None:
            state["auto_proceed"] = b.auto_proceed
            store.log(f"auto proceed {'on' if b.auto_proceed else 'off'}")
        store.save(state)
        if turned_on:                                                                      # a document is waiting for approval: with auto proceed there is nothing to wait for
            waiting = next((x for x in STAGES if state["stages"][str(x.n)]["status"] == "review"), None)
            sid = state.get("session_id")
            if waiting and not (sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running):
                approve_stage(store, state, waiting.n, auto=True)
                await proceed_after(proj, store, waiting.n)
                state = store.load()
        return view(proj, store, state, await installed())

    @r.get("/api/orchestrator/{pid}/files")
    async def list_docs(pid: int, pipeline: str = "main"):
        """The documents that exist in <project>/docs/: the stage documents, the changelog, the run report and any other Markdown file, with the stage each belongs to."""
        _, store = store_of(pid, pipeline)
        by_doc = {s.doc: s for s in STAGES}
        out = []
        if store.docs.is_dir():
            for f in sorted(store.docs.iterdir(), key=lambda x: x.name):
                if f.is_file() and f.suffix.lower() == ".md" and not f.is_symlink():
                    stage = by_doc.get(f.name)
                    kind = "stage" if stage else "changelog" if f.name == "CHANGELOG.md" else "report" if f.name == "08-run-report.md" else "other"
                    out.append({"name": f.name, "kind": kind, "stage": stage.n if stage else None, "stage_name": stage.name if stage else None, "size": f.stat().st_size, "modified": int(f.stat().st_mtime)})
        return {"files": out}

    @r.get("/api/orchestrator/{pid}/file")
    async def read_doc_file(pid: int, name: str, pipeline: str = "main"):
        """One document of docs/ by its file name, to read (stage documents are edited through /docs/{n})."""
        _, store = store_of(pid, pipeline)
        if "/" in name or "\\" in name or not name.lower().endswith(".md") or name.startswith("."):
            raise HTTPException(400, "Only a Markdown file directly in docs/ can be shown.")
        p = store.docs / name
        if not p.is_file() or p.is_symlink():
            raise HTTPException(404, "unknown document")
        if p.stat().st_size > 2_000_000:
            raise HTTPException(413, "The document is too large to show.")
        return {"name": name, "text": p.read_text(errors="replace")}

    @r.get("/api/orchestrator/{pid}/docs/{n}")
    async def get_doc(pid: int, n: int, pipeline: str = "main"):
        _, store = store_of(pid, pipeline)
        st = stage_or_404(n)
        text = store.read_doc(st.doc)
        return {"doc": st.doc, "exists": text is not None, "text": text or "", "template": st.template}

    @r.put("/api/orchestrator/{pid}/docs/{n}")
    async def put_doc(pid: int, n: int, b: OrchDoc, pipeline: str = "main"):
        """You edit a document by hand. An approved one goes back to review (and what was built on it becomes stale)."""
        proj, store = store_of(pid, pipeline)
        st = stage_or_404(n)
        if ctx.runtimes.get(store.load().get("session_id") or -1) and ctx.runtimes[store.load()["session_id"]].running:
            raise HTTPException(409, "A stage is running; wait for it to finish or stop it.")
        store.write_doc(st.doc, b.text)
        store.log(f"stage {n} {st.name}: document edited by the user")
        state = store.load()
        e = state["stages"][str(n)]
        if e["status"] in ("pending", "failed", "stale"):
            e.update(status="review", reason="", updated=int(time.time()))
            store.save(state)
        return view(proj, store, state, await installed())

    async def launch(proj: dict, store: Store, n: int, feedback: str = "") -> dict:
        """Start stage n in the background (HTTPException when it may not start). With auto proceed on, each stage that finishes is approved and the next one starts, until
        the last stage, a failure, a denied permission, the step cap or a stop; with it off the chain ends at the first document waiting for approval."""
        st = stage_or_404(n)
        state = store.reconcile(store.load())
        if n == 1 and not state["request"]:
            raise HTTPException(400, "Describe what to build first (the request).")
        why = can_run(state, n)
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
        tctx = ToolContext(project=proj, session_id=sess["id"], agent=st.agent, perms=rt.perms, db=db, runner=ctx.runner, emit=rt.emit, request=rt.request_permission)

        async def job():
            cur, cur_model, fb = n, model or "", feedback
            try:
                while True:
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
                        store.log(f"auto proceed stopped before stage {cur}: no model chosen")
                        break
                    if cur_model and sessions.get(sess["id"])["model"] != cur_model:
                        sessions.update(sess["id"], model=cur_model)
            except asyncio.CancelledError:
                rt.reject_all()
                store.mutate(state, lambda x: x["stages"][str(cur)].update(status="failed", reason="You stopped it.", updated=int(time.time())))
                if state.get("current_run"):
                    RunLog(store.dir).append(state["current_run"], "stage_end", stage=cur, status="failed", reason="You stopped it.", ms=0, model=cur_model)
                store.log(f"stage {cur} {BY_N[cur].name}: stopped by the user")
                await rt.emit({"type": "run_end", "status": "stopped"})
                await rt.emit({"type": "orchestrator", "stage": cur, "status": "failed", "reason": "You stopped it."})
            except Exception:
                pass                                                                  # the stage recorded its failure and the run reported the error

        rt.task = asyncio.create_task(job())
        return {"session_id": sess["id"], "stage": n}

    async def proceed_after(proj: dict, store: Store, n: int) -> bool:
        """After stage n was approved: start the next stage (when there is one that still has to be done). False when nothing was started."""
        if n >= 7:
            return False
        state = store.load()
        if state["stages"][str(n + 1)]["status"] not in ("pending", "stale", "failed"):
            return False
        try:
            await launch(proj, store, n + 1)
        except HTTPException:
            return False                                                                  # no model chosen, something already running...: you start it yourself
        return True

    @r.post("/api/orchestrator/{pid}/stages/{n}/run")
    async def run_stage(pid: int, n: int, b: OrchRun, pipeline: str = "main"):
        proj, store = store_of(pid, pipeline)
        return await launch(proj, store, n, b.feedback.strip())

    @r.post("/api/orchestrator/{pid}/stages/{n}/approve")
    async def approve(pid: int, n: int, pipeline: str = "main"):
        """Approve the document of stage n; the next stage starts by itself."""
        proj, store = store_of(pid, pipeline)
        stage_or_404(n)
        state = store.reconcile(store.load())
        try:
            approve_stage(store, state, n)
        except ValueError as e:
            raise HTTPException(409, str(e))
        await proceed_after(proj, store, n)
        return view(proj, store, store.load(), await installed())

    @r.post("/api/orchestrator/{pid}/stages/{n}/reset")
    async def reset(pid: int, n: int, pipeline: str = "main"):
        """Start this stage over: it and every later stage go back to not started (their documents stay on disk until they are made again)."""
        proj, store = store_of(pid, pipeline)
        stage_or_404(n)
        state = store.load()
        sid = state.get("session_id")
        if sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running:
            raise HTTPException(409, "A stage is running; wait for it to finish or stop it.")
        for s in STAGES:
            if s.n >= n:
                state["stages"][str(s.n)].update(status="pending", attempts=0, reason="", approved_sha="", change="", updated=int(time.time()))
        if n == 1:
            state["current_run"] = None
        store.save(state)
        store.log(f"stages {n}-7 reset by the user")
        return view(proj, store, state, await installed())

    @r.post("/api/orchestrator/{pid}/change")
    async def change(pid: int, b: OrchChange, pipeline: str = "main"):
        """A change request: recorded in docs/CHANGELOG.md, and the stages from `from_stage` on (when it is blank: chosen from the wording) become stale. Each one then
        updates its own document, code or tests with the change in front of it and the instruction to touch only what it requires; you approve again, and verification
        re-runs the real tests. It starts a new run in the log."""
        proj, store = store_of(pid, pipeline)
        state = store.reconcile(store.load())
        first = b.from_stage or suggest_from_stage(b.text)
        started = [s for s in STAGES if s.n >= first and state["stages"][str(s.n)]["status"] != "pending"]
        if not started:
            raise HTTPException(409, "Nothing has been done from that stage on, so there is nothing to update; just run it.")
        log = RunLog(store.dir)
        state["current_run"] = log.new_run(f"change request: {b.text.strip()[:120]}")
        log.append(state["current_run"], "change", text=b.text.strip()[:500], from_stage=first)
        for s in started:
            state["stages"][str(s.n)].update(status="stale", reason=f"Change request: {b.text.strip()[:120]}", change=b.text.strip(), approved_sha="", updated=int(time.time()))
            log.append(state["current_run"], "stale", stage=s.n)
        state["changes"].append({"at": int(time.time()), "text": b.text.strip(), "from_stage": first})
        store.save(state)
        store.append_changelog(f"{b.text.strip()}\n\nRe-do from stage {first} ({BY_N[first].name}): " + ", ".join(s.name for s in started))
        store.log(f"change request from stage {first}: {b.text.strip()[:200]}")
        return view(proj, store, state, await installed())

    # ------------------------------------------------------------------ the run log and the analyzer
    def run_or_404(store: Store, rid: str) -> list[dict]:
        events = RunLog(store.dir).read(rid) if RUN_ID.match(rid) else []
        if not events:
            raise HTTPException(404, "unknown run")
        return events

    @r.get("/api/orchestrator/{pid}/runs")
    async def runs(pid: int, pipeline: str = "main"):
        _, store = store_of(pid, pipeline)
        return {"current": store.load().get("current_run"), "runs": RunLog(store.dir).list_runs()}

    @r.get("/api/orchestrator/{pid}/runs/{rid}")
    async def run_detail(pid: int, rid: str, pipeline: str = "main"):
        """The log of one run (every step) and the stage timeline drawn from it."""
        _, store = store_of(pid, pipeline)
        events = run_or_404(store, rid)
        return {"run": rid, "label": events[0].get("label", ""), "events": events[-500:], "timeline": stage_timeline(events), "report": build_report(rid, events)}

    @r.get("/api/orchestrator/{pid}/runs/{rid}/report")
    async def run_report(pid: int, rid: str, pipeline: str = "main"):
        """The analyzer: outcomes, time, tool calls, repair rounds and failing tests per stage, read from the run's log."""
        _, store = store_of(pid, pipeline)
        rep = build_report(rid, run_or_404(store, rid))
        return {**rep, "markdown": report_markdown(rep)}

    @r.post("/api/orchestrator/{pid}/runs/{rid}/report/export")
    async def export_report(pid: int, rid: str, pipeline: str = "main"):
        """Write docs/08-run-report.md."""
        _, store = store_of(pid, pipeline)
        rep = build_report(rid, run_or_404(store, rid))
        store.write_doc("08-run-report.md", report_markdown(rep))
        store.log(f"run report written for {rid}")
        return {"ok": True, "path": "docs/08-run-report.md"}

    return r
