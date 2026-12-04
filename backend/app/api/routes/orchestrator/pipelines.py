"""One pipeline: its view, the setup, the one prompt, documents, running, stopping, approving, resetting and change requests."""
from __future__ import annotations

import asyncio
from pathlib import Path
import time
import uuid

from fastapi import HTTPException, Request

from ....orchestrator import intent as intents
from ....orchestrator import obsidian
from ....orchestrator.console import Console
from ....orchestrator.pipeline import detect_test_command
from ....orchestrator.runlog import RunLog
from ....orchestrator.stages import BY_N, DEFAULT_CODER, ROLES, STAGES, suggest_from_stage
from ....orchestrator.state import Store, approve_stage, can_run, list_pipelines
from ....system import fileops
from ....toolchain import sandbox as sbx
from ...guards import require_local_caller
from ...schemas import OrchPromptIn, OrchObsidianIn, OrchDebugIn, OrchChange, OrchDoc, OrchRun, OrchSetup


def mount(r, o) -> None:
    chosen_for, ctx, db, installed, launch, model_for, probe, recommended_for, sid_of, stage_or_404, store_of = o.chosen_for, o.ctx, o.db, o.installed, o.launch, o.model_for, o.probe, o.recommended_for, o.sid_of, o.stage_or_404, o.store_of
    async def post_debug(*a, **k):                                                           # (defined in another module of this package)
        return await o.post_debug(*a, **k)


    def children_view(project_path: str, state: dict) -> list[dict]:
        """The child pipelines the Orchestrator started, each with where its own phases stand, so the pipeline panel can draw them."""
        out = []
        for c in state["children"]:
            cs = Store(project_path, c["id"]).load()
            out.append({**c, "stages": [{"n": s.n, "name": s.name, "status": cs["stages"][str(s.n)]["status"]} for s in STAGES], "request": cs["request"][:200]})
        return out

    def sandbox_status() -> dict:
        """What the page tells the owner about the sandbox: on and working, on but unable to start (with the fix), or switched off by the owner."""
        if sbx.backend_from(db.get_setting("sandbox")) == "off":
            return {"mode": "off", "ready": False, "why": "The sandbox is switched off in Settings: commands run with your own permissions, like in the chat."}
        ok, why = probe.ready()
        return {"mode": "bwrap", "ready": ok, "why": why}

    def view(proj: dict, store: Store, state: dict, have: set[str]) -> dict:
        state = store.reconcile(state)
        sid = sid_of(state)
        rt = ctx.runtimes.get(sid) if sid else None
        out = []
        for s in STAGES:
            e = state["stages"][str(s.n)]
            text = store.read_doc(s.doc)
            out.append({"n": s.n, "key": s.key, "name": s.name, "agent": s.agent, "role": s.role, "doc": s.doc, "exists": text is not None, "chars": len(text or ""),
                        "model": model_for(state, s.role, have), "model_chosen": chosen_for(state, s.role, have) is not None, "blocked": can_run(state, s.n, manual=True), **e})
        return {"project": {"id": proj["id"], "name": proj["name"], "path": proj["path"]}, "pipeline": next((x for x in list_pipelines(proj["path"]) if x["id"] == store.pipeline), {"id": store.pipeline, "name": store.pipeline}),
                "pipelines": list_pipelines(proj["path"]), "request": state["request"], "session_id": sid, "running": bool(rt and rt.running),
                "models": state["models"], "roles": list(ROLES), "default_coder": DEFAULT_CODER, "default_coder_installed": DEFAULT_CODER in have, "recommended": {r: dict(zip(("model", "why"), recommended_for(r, have))) for r in ROLES}, "installed": sorted(have), "sandbox": sandbox_status(), "current_run": state.get("current_run"), "auto_proceed": state.get("auto_proceed", False), "test_command": state["test_command"], "detected_test_command": detect_test_command(store.root),
                "parent": state["parent"], "children": children_view(proj["path"], state), "merge": state["merge"], "write_set": state["write_set"], "stages": out, "changes": state["changes"][-10:], "changelog": store.read_doc("CHANGELOG.md") is not None, "thread": store.load()["thread"][-120:]}

    @r.get("/api/orchestrator/{pid}")
    async def get_orchestrator(pid: int, pipeline: str = "main"):
        proj, store = store_of(pid, pipeline)
        return view(proj, store, store.load(), await installed())

    @r.put("/api/orchestrator/{pid}/setup")
    async def setup(pid: int, b: OrchSetup, pipeline: str = "main"):
        proj, store = store_of(pid, pipeline)
        state = store.load()
        if b.request is not None:
            if b.request.strip() and b.request.strip() != state["request"]:
                store.say("user", "request", b.request)
                state = store.load()
            if b.request.strip() != state["request"]:
                state["request_id"] = uuid.uuid4().hex[:12]                                    # (the children of a request are counted per request)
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
            sid = sid_of(state)
            if waiting and not (sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running):
                approve_stage(store, state, waiting.n, auto=True)
                await proceed_after(proj, store, waiting.n)
                state = store.load()
        return view(proj, store, state, await installed())

    @r.post("/api/orchestrator/{pid}/obsidian")
    async def open_in_obsidian(pid: int, b: OrchObsidianIn, request: Request, pipeline: str = "main"):
        """Open the pipeline's documents in Obsidian: the project's docs/ folder as a vault, or one note in it. The index note and the vault settings are written first, so the links work."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        state = store.load()
        obsidian.write_index(store, state, proj["name"])
        rel = None
        if b.file:
            target = (Path(proj["path"]) / "docs" / b.file).resolve()
            try:
                target.relative_to((Path(proj["path"]) / "docs").resolve())
            except ValueError:
                raise HTTPException(400, "That file is not inside the docs folder.")
            if not target.is_file():
                raise HTTPException(404, "That note does not exist yet.")
            rel = b.file
        uri = obsidian.vault_uri(proj["path"], rel)
        try:
            await asyncio.to_thread(fileops.open_obsidian, uri)
        except (RuntimeError, OSError) as e:
            raise HTTPException(501, f"Obsidian could not be started ({e}). Install Obsidian and open {Path(proj['path']) / 'docs'} as a vault.")
        return {"ok": True, "uri": uri, "vault": str(Path(proj["path"]) / "docs")}

    async def understand(text: str, state: dict, hint: int | None) -> tuple[str, str, str]:
        """(intent, how it was decided, the text without a /command): a /command is taken as said; else a small model decides; if it cannot, simple rules do."""
        said, body = intents.slash(text)
        if said:
            return said, "command", body
        statuses = {s.n: state["stages"][str(s.n)]["status"] for s in STAGES}
        has = bool(state.get("request"))
        try:
            models = await ctx.ollama.list_models()
            model = intents.pick_model(models, db.get_setting("intent_model") or "")
            if model:
                reply = await asyncio.wait_for(ctx.ollama.chat_once(model, intents.messages(body, has, statuses, {s.n: s.name for s in STAGES}), 2048, {"temperature": 0}, False), 60)
                got = intents.parse(reply)
                if got:
                    if got == "feedback" and not any(v in ("review", "failed", "running") for v in statuses.values()):
                        got = "change" if any(v == "approved" for v in statuses.values()) else got
                    if not has:
                        got = "request"                                                             # nothing exists yet: whatever it is, it is the request
                    return got, "model", body
        except Exception:  # noqa: BLE001 - no model, Ollama down, a slow answer: the rules decide
            pass
        return intents.by_rules(body, has, statuses), "rules", body

    @r.post("/api/orchestrator/{pid}/prompt")
    async def prompt(pid: int, b: OrchPromptIn, request: Request, pipeline: str = "main"):
        """The one prompt box. The message is a new request, feedback on a phase, a change request or an error to debug: a small model works out which (or you start with /request, /feedback,
        /change or /debug), and it is handled like that kind of message. A new request in a project that already has work in it is taken as a change request: a second pipeline is only ever started by the Orchestrator itself. Answer: {intent, via, pipeline, ...}."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        state = store.reconcile(store.load())
        sid = sid_of(state)
        if sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running:
            raise HTTPException(409, "Something is running in this pipeline: wait for it to finish (or stop it) before sending.")
        if b.intent:
            intent, via, text = b.intent, "page", b.text.strip()
        else:
            intent, via, text = await understand(b.text, state, b.stage)
        if not text:
            raise HTTPException(400, f"Write what the {intent} is after /{intent}.")
        out = {"intent": intent, "via": via, "pipeline": store.pipeline}
        if intent == "request" and state.get("request") and any(e["status"] != "pending" for e in state["stages"].values()):
            intent = out["intent"] = "change"                                                  # a pipeline is not started by hand: more work on this project is a change request (only the Orchestrator starts a child pipeline)
            out["note"] = "This project already has a request, so your message was taken as a change request."
        if intent == "request":
            await setup(pid, OrchSetup(request=text), out["pipeline"])
            await launch(proj, store, 1, "")
        elif intent == "feedback":
            n = b.stage or next((s.n for s in STAGES if state["stages"][str(s.n)]["status"] in ("review", "failed")), None) or next((s.n for s in STAGES if state["stages"][str(s.n)]["status"] != "approved"), None)
            if n is None:                                                                      # everything is approved: there is no phase to give feedback on
                intent = out["intent"] = "change"
                await change(pid, OrchChange(text=text), out["pipeline"])
            else:
                store.say("user", "feedback", text, stage=n)
                await launch(proj, store, n, text)
                out["stage"] = n
        elif intent == "change":
            await change(pid, OrchChange(text=text), out["pipeline"])
        else:
            await post_debug(pid, OrchDebugIn(text=text), request, out["pipeline"])
        return out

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
        store.log(f"{st.name}: document edited by the user")
        state = store.load()
        e = state["stages"][str(n)]
        if e["status"] in ("pending", "failed", "stale"):
            e.update(status="review", reason="", updated=int(time.time()))
            store.save(state)
        return view(proj, store, state, await installed())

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
        if b.feedback.strip():
            store.say("user", "feedback", b.feedback, stage=n)
        return await launch(proj, store, n, b.feedback.strip())

    @r.get("/api/orchestrator/{pid}/console")
    async def get_console(pid: int, pipeline: str = "main", stage: int | None = None, after: int = 0, before: int = 0, limit: int = 200):
        """The pipeline's console, kept in <project>/.zeus: the newest `limit` lines (default), the ones after line `after` (to follow a run) or the ones before line `before` (to scroll back),
        for one phase (`stage`; 8 is the deployment, 9 the debugger) or all of them. {lines: [{n, t, stage, kind, text}], first, last, more}."""
        _, store = store_of(pid, pipeline)
        if stage is not None and not (1 <= stage <= 9):
            raise HTTPException(400, "unknown phase")
        return Console(store.dir).read(stage, max(0, after), max(0, before), limit)

    @r.post("/api/orchestrator/{pid}/stop")
    async def stop_run(pid: int, request: Request, pipeline: str = "main"):
        """Stop what this pipeline is doing: a running stage (it goes to failed with "You stopped it." and can be retried), the debugger or the deployment. Waiting permission questions are
        refused, the commands the run started are killed, and with auto proceed on the chain ends here."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        state = store.load()
        sid = sid_of(state)
        rt = ctx.runtimes.get(sid) if sid else None
        if not (rt and rt.running):
            raise HTTPException(409, "Nothing is running in this pipeline.")
        rt.reject_all()
        rt.task.cancel()
        for _ in range(100):                                                                  # its cleanup (the stage marked as stopped) is done when the task is
            if not rt.running:
                break
            await asyncio.sleep(0.05)
        store.log("stopped by the user")
        return view(proj, store, store.load(), await installed())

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
        sid = sid_of(state)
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
        store.append_changelog(f"{b.text.strip()}\n\nRe-do from {BY_N[first].name}: " + ", ".join(s.name for s in started))
        store.log(f"change request from {BY_N[first].name}: {b.text.strip()[:200]}")
        store.say("user", "change", b.text, stage=first)
        begin = started[0].n                                                                  # the first phase it touches starts by itself; the others follow as each is approved (by you, or at once with Auto proceed)
        try:
            await launch(proj, store, begin, "")
        except HTTPException as e:                                                            # (no model, or something is already running): say why instead of waiting silently
            store.say("system", "note", f"The change is recorded, but {stage_or_404(begin).name} did not start by itself: {e.detail}", status="failed")
        return view(proj, store, store.load(), await installed())
