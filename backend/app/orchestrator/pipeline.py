"""Runs one stage: builds its task from only the documents it needs, runs it with the normal agent engine, checks what it produced, and records the outcome
(review / failed with the reason). Verification (stage 7) runs the project's real test runner and writes its output into the document; when tests fail it
sends the failure to the coder for at most `MAX_REPAIRS` repair rounds, then stops for a human. Every step goes to the run log (runlog.py)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from ..agents.engine import AgentEngine, AgentSpec
from ..agents.prompts import SYSTEM_PROMPT
from ..toolchain.engine import ollama_tools
from .repair import MAX_REPAIRS, STALL_LIMIT, failing_files, failing_tests, relevant_section, repair_prompt, signature
from .runlog import RunLog, summarize_args
from . import testcmd
from ..workspace import skillselect
from ..toolchain import checkpoints
from . import launch as launcher, obsidian, plancheck, review, smoke
from .sourcefiles import broken_files, code_fingerprint, source_files, unmet_toolkits
from .stages import BY_N, CHANGE_FOCUS, CODE_TOOLS, DEBUG, DEBUG_PERSONA, DEPLOY, PERSONA, ROLES, STAGE_FOCUS, Stage, build_prompt, debug_prompt
from .state import Store, can_run, sha

REASONS = {"step_limit": "it hit the step limit before finishing", "loop_detected": "it repeated the same step (a loop)", "stopped": "it was stopped",
           "error": "the model or Ollama reported an error"}
REPAIR_PERSONA = ("\n\nYou are the debugger in a staged development process run by Zeus-Agent's Orchestrator. The tests failed; repair the project with the smallest change. "
                  "Use RELATIVE paths and edit_file for existing files.")


def detect_test_command(root: Path, override: str = "", plan: str | None = None) -> str | None:
    """How to run this project's tests (see testcmd.detect)."""
    return testcmd.detect(root, override, plan)


def files_under(root: Path, folder: str) -> int:
    d = root / folder
    return sum(1 for p in d.rglob("*") if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith(".")) if d.is_dir() else 0


# Skills a phase always gets: its documents are Obsidian Markdown (phases that write one), the code it writes or changes carries Doxygen comments (the building phase and the debugger).
DOC_SKILL = ("obsidian-documents", "the Orchestrator writes its documents in Obsidian's Markdown")
CODE_SKILL = ("doxygen", "the Orchestrator documents its code with Doxygen")
FORCED = {1: (DOC_SKILL,), 2: (DOC_SKILL,), 3: (DOC_SKILL,), 4: (DOC_SKILL,), 5: (CODE_SKILL, DOC_SKILL), 6: (DOC_SKILL,), 8: (DOC_SKILL,), 9: (CODE_SKILL,)}


class Pipeline:
    def __init__(self, engine: AgentEngine):
        self.engine = engine
        self.escalate = None                       # async (role, current model) -> a clearly stronger installed model or None (set by the API layer, which knows the models)

    def _spec(self, st: Stage) -> AgentSpec:
        return AgentSpec(name=st.agent, system_prompt=SYSTEM_PROMPT, tools=[t for t in ollama_tools(orchestrator=True) if t["function"]["name"] in st.tools],
                         persona=PERSONA.format(agent=st.agent.replace("-", " ")), allowed=set(st.tools))

    def pick_skills(self, ctx, store: Store, state: dict, n: int, extra: str = "") -> list[dict]:
        """The skills for a phase: chosen from the project's request, what the phase is about, and a change request or failure being worked on, in this project's folder. [] when
        automatic choice is off or there are no skills."""
        if self.engine.db.get_setting("auto_skills") == "off" or not ctx.skills:
            return []
        try:
            design = (store.read_doc("04-lld.md") or "")[:1500] if n >= 5 else ""                       # the design says which language and framework the code uses
            text = f"{state.get('request', '')[:1500]} {STAGE_FOCUS.get(n, '')} {extra} {design}"
            picked = skillselect.select(ctx.skills(), text, str(store.root))
            for slug, why in FORCED.get(n, ()):                                                         # what every phase of this kind uses, whatever the request says
                if not any(p["skill"]["slug"] == slug for p in picked):
                    sk = next((s for s in ctx.skills() if s["slug"] == slug), None)
                    if sk:
                        picked = [*picked[:3], {"skill": sk, "score": 99, "why": [why]}]
            return picked
        except Exception:  # noqa: BLE001 - a help, never a reason to stop a phase
            return []

    @staticmethod
    def _mark(store: Store, state: dict, n: int, **kw) -> None:
        store.mutate(state, lambda s: s["stages"][str(n)].update(updated=int(time.time()), **kw))

    @staticmethod
    def ensure_run(store: Store, state: dict, label: str = "") -> str:
        """The run the next events belong to: the current one, or a new one (the first stage of a pass, a change request)."""
        log = RunLog(store.dir)
        if not state.get("current_run") or not log.read(state["current_run"]):
            rid = log.new_run(label or "pipeline run")
            store.mutate(state, lambda s: s.update(current_run=rid))
        return state["current_run"]

    async def _agent_run(self, ctx, session, spec: AgentSpec, prompt: str, st: Stage, log: RunLog, run: str, model: str, extra: dict | None = None) -> list[dict]:
        """One agent run with its steps logged (tool, short arguments, result, duration). Returns the events it emitted."""
        events: list[dict] = []
        pending: list[tuple[str, str, float]] = []
        real_emit = ctx.emit

        async def emit(ev: dict):
            events.append(ev)
            t = ev.get("type")
            if t == "tool_call":
                pending.append((ev["name"], summarize_args(ev.get("args")), time.monotonic()))
            elif t == "tool_result":
                name, summary, t0 = next((p for p in pending if p[0] == ev.get("name")), (ev.get("name", "?"), "", time.monotonic()))
                if pending and (name, summary, t0) in pending:
                    pending.remove((name, summary, t0))
                log.append(run, "step", stage=st.n, agent=spec.name, model=model, tool=name, args=summary, ok=bool(ev.get("ok", True)),
                           result=str(ev.get("output", ""))[:160].replace("\n", " "), ms=round((time.monotonic() - t0) * 1000), **(extra or {}))
            if t == "sandbox":
                log.append(run, "sandbox", stage=st.n, agent=spec.name, backend=ev.get("backend"), network=ev.get("network"), command=str(ev.get("command", ""))[:200], reached=ev.get("reached", []))
            elif t == "sandbox_denied":
                log.append(run, "sandbox_denied", stage=st.n, agent=spec.name, command=str(ev.get("command", ""))[:200], finding=str(ev.get("finding", ""))[:300])
            if t == "write_refused":
                log.append(run, "write_refused", stage=st.n, agent=spec.name, tool=ev.get("tool"), path=ev.get("path"), reason=ev.get("reason"))
            await real_emit({**ev, "stage": st.n} if t in ("run_start", "run_end") else ev)

        ctx.emit = emit
        try:
            await self.engine.run(ctx, session, prompt, spec)
        finally:
            ctx.emit = real_emit
        return events

    async def run_stage(self, ctx, session: dict, store: Store, state: dict, n: int, feedback: str = "", model: str = "") -> dict:
        """Run stage n (the caller has checked can_run). Returns the stage's state entry. Never raises for a model failure: the entry says why it failed."""
        st = BY_N[n]
        await ctx.emit({"type": "stage_start", "stage": n})                          # (the console files what follows under this phase)
        entry = dict(state["stages"][str(n)])                                       # how the stage stood when it was asked to run
        change = entry.get("change", "")
        previous = store.read_doc(st.doc) or ""
        before = sha(previous) if previous else ""
        run = self.ensure_run(store, state, "pipeline run")
        log = RunLog(store.dir)
        picked = self.pick_skills(ctx, store, state, n, (CHANGE_FOCUS + " " + change) if change else "")
        names = [p["skill"]["name"] for p in picked]
        self._mark(store, state, n, status="running", reason="", attempts=entry["attempts"] + 1, skills=names)
        log.append(run, "stage_start", stage=n, agent=st.agent, model=model, attempt=entry["attempts"] + 1, role=st.role, skills=names)
        store.log(f"{st.name}: started (attempt {entry['attempts'] + 1}, agent {st.agent}, model {model or 'none'}, run {run})")
        t0 = time.monotonic()
        try:
            if n == 7:
                ok, reason = await self._verify(ctx, session, store, state, log, run, model)
            else:
                docs = {name: store.read_doc(name) or "" for name in st.reads}
                prompt = build_prompt(st, state.get("request", ""), docs, previous if change or feedback or entry["status"] == "stale" else "", change, feedback, store.docs_rel)
                spec = self._spec(st)
                spec.preset_skills = picked                                                  # (the phase's skills, not whatever the long prompt happens to mention)
                ok, reason = await self._self_heal(ctx, session, spec, prompt, st, log, run, model, store, before, previous)
        except Exception as e:  # noqa: BLE001 - the run reports its own error; the stage records it
            ok, reason = False, f"{type(e).__name__}: {e}"
        status = "review" if ok else "failed"
        if ok:
            self._obsidian(store, st.doc, n)
            self._mark(store, state, n, status="review", reason="", change="", attempts=0)
            store.log(f"{st.name}: document ready for review ({st.doc})")
            if change:
                store.append_changelog(f"{st.name}: updated {store.docs_rel}/{st.doc}")
        else:
            config_problem = reason.startswith("No way to run the tests")                    # fixed by a setting, not by trying again: it does not count towards the limit
            self._mark(store, state, n, status="failed", reason=reason, **({"attempts": 0} if config_problem else {}))
            store.log(f"{st.name}: FAILED - {reason}")
        log.append(run, "stage_end", stage=n, status=status, reason=reason, ms=round((time.monotonic() - t0) * 1000), model=model)
        store.say("system", "stage", (f"{st.name} is ready for your review: docs/{st.doc}." if ok else f"{st.name} stopped: {reason}"), stage=n, status=status)
        await ctx.emit({"type": "orchestrator", "stage": n, "status": status, "reason": reason if not ok else ""})
        return state["stages"][str(n)]

    async def run_deploy(self, ctx, session: dict, store: Store, state: dict, model: str) -> dict:
        """Prepare deployment (the optional step after stage 7): an agent with the deployment skill writes the Dockerfile, compose file, environment example and docs/deployment.md, and the command
        that deploys is read from the document. Returns the state's `deploy` entry; a failure says why."""
        await ctx.emit({"type": "stage_start", "stage": 8})
        entry = state["deploy"]
        run = self.ensure_run(store, state, "pipeline run")
        log = RunLog(store.dir)
        picked = self.pick_skills(ctx, store, state, 8)
        names = [p["skill"]["name"] for p in picked]
        store.mutate(state, lambda s: s["deploy"].update(status="running", reason="", updated=int(time.time()), skills=names))
        log.append(run, "stage_start", stage=8, agent=DEPLOY.agent, model=model, attempt=1, role=DEPLOY.role, skills=names)
        store.log(f"deployment: started (agent {DEPLOY.agent}, model {model}, skills {names or 'none'})")
        t0 = time.monotonic()
        previous = store.read_doc(DEPLOY.doc) or ""
        before = sha(previous) if previous else ""
        ok, reason = False, ""
        try:
            docs = {name: store.read_doc(name) or "" for name in DEPLOY.reads}
            spec = self._spec(DEPLOY)
            spec.preset_skills = picked
            def more(store=store):
                return "The agent wrote the document but no deployment files (a Dockerfile or a compose file)." if not testcmd.deploy_files(store.root) else ""
            ok, reason = await self._self_heal(ctx, session, spec, build_prompt(DEPLOY, state.get("request", ""), docs, previous, "", "", store.docs_rel), DEPLOY, log, run, model, store, before, previous, more)
        except Exception as e:  # noqa: BLE001
            ok, reason = False, f"{type(e).__name__}: {e}"
        if ok:
            self._obsidian(store, DEPLOY.doc, 8)
        command = testcmd.deploy_command(store.root, store.read_doc(DEPLOY.doc)) if ok else ""
        if ok and not command:
            ok, reason = False, "The deployment document does not say how to deploy: it needs a line like Deploy: `docker compose up -d --build`."
        status = "review" if ok else "failed"
        store.mutate(state, lambda s: s["deploy"].update(status=status, reason=reason, updated=int(time.time()), command=command or ""))
        store.log(f"deployment: {'ready (' + command + ')' if ok else 'FAILED - ' + reason}")
        log.append(run, "stage_end", stage=8, status=status, reason=reason, ms=round((time.monotonic() - t0) * 1000), model=model)
        await ctx.emit({"type": "orchestrator", "stage": 8, "status": status, "reason": reason})
        return state["deploy"]

    @staticmethod
    def _obsidian(store: Store, doc: str, n: int) -> None:
        """Give a finished document Obsidian's properties and links (orchestrator/obsidian.py). A failure to do so never fails a stage."""
        try:
            text = store.read_doc(doc)
            if text:
                store.write_doc(doc, obsidian.normalize(text, store, n, store.home.name))
        except OSError:
            pass

    @staticmethod
    def debug_context(store: Store, state: dict) -> dict[str, str]:
        """What is already known when the user reports a problem: the request, the last launch output, test results and pipeline log, and the top-level files."""
        def tail(path: Path, n: int) -> str:
            try:
                return path.read_text(errors="replace")[-n:].strip()
            except OSError:
                return ""
        try:
            files = ", ".join(sorted(p.name + ("/" if p.is_dir() else "") for p in store.root.iterdir() if p.name not in (".git", "node_modules", ".venv", "__pycache__"))[:40])
        except OSError:
            files = ""
        return {"request": state.get("request", ""), "launch_log": tail(store.dir / "launch.log", 2500), "test_results": (store.read_doc("07-test-results.md") or "")[-2500:],
                "run_log": tail(store.dir / "runs.log", 1200), "files": files}

    async def run_debug(self, ctx, session: dict, store: Store, state: dict, model: str, entry_id: str, text: str) -> dict:
        """A debug run on the user's report: the debugger agent (with the skills for fixing) investigates and changes code, the project's tests are run again, and the outcome is written to the
        entry in the state, to docs/debug-log.md and to the changelog. Returns the entry; never raises for a model failure."""
        await ctx.emit({"type": "stage_start", "stage": 9})
        run = self.ensure_run(store, state, "debugging")
        log = RunLog(store.dir)
        history = [d for d in state.get("debug", []) if d["id"] != entry_id and d.get("status") != "running"]
        picked = self.pick_skills(ctx, store, state, 9, text[:1200])
        names = [p["skill"]["name"] for p in picked]
        store.mutate(state, lambda s: next(d for d in s["debug"] if d["id"] == entry_id).update(skills=names, run=run))
        log.append(run, "stage_start", stage=9, agent=DEBUG.agent, model=model, attempt=1, role=DEBUG.role, skills=names)
        store.log(f"debug: started ({text[:80]!r}, model {model}, skills {names or 'none'})")
        t0 = time.monotonic()
        spec = self._debug_spec()
        spec.preset_skills = picked
        status, summary, changed, tests, launched = "done", "", [], "", ""
        try:
            events = await self._agent_run(ctx, session, spec, debug_prompt(text, self.debug_context(store, state), history), DEBUG, log, run, model)
            end = next((e for e in reversed(events) if e.get("type") == "run_end"), {})
            summary = next((e.get("text", "") for e in reversed(events) if e.get("type") == "assistant_end" and e.get("text")), "").strip()
            changed = sorted({str(e["args"].get("path")) for e in events if e.get("type") == "tool_call" and e.get("name") in ("create_file", "edit_file", "delete_file")
                              and isinstance(e.get("args"), dict) and e["args"].get("path")})
            if any("Permission denied" in str(e.get("output", "")) for e in events if e.get("type") == "tool_result"):
                status, summary = "failed", "A permission was denied, so the debugger stopped. " + summary
            elif end.get("status") != "completed":
                status, summary = "failed", summary or f"The run ended early ({end.get('status', 'error')})."
            if status == "done" and changed:
                cmd = detect_test_command(store.root, state.get("test_command", ""), store.read_doc("06-test-plan.md"))
                if cmd:
                    ok, output, denied = await self._run_tests(ctx, DEBUG, cmd, log, run, 1)
                    tests = "denied" if denied else ("passed" if ok else "failed: " + "; ".join(failing_tests(output)[:5] or [output.strip()[-200:]]))
            if status == "done":                                                                  # run it: the fix is proven by starting the project, not by describing how to
                launched, summary, changed2 = await self._launch_loop(ctx, session, spec, store, state, log, run, model, text, summary)
                changed = sorted({*changed, *changed2})
                if launched and not launched.startswith("ok"):
                    status = "failed"
        except Exception as e:  # noqa: BLE001 - the entry reports it
            status, summary = "failed", f"{type(e).__name__}: {e}"
        entry = {"status": status, "summary": summary[:2500], "files": changed[:30], "tests": tests, "launch": launched, "updated": int(time.time())}
        store.mutate(state, lambda s: next(d for d in s["debug"] if d["id"] == entry_id).update(entry))
        first = text.strip().splitlines()[0][:120] if text.strip() else "(empty)"
        store.docs.mkdir(parents=True, exist_ok=True)
        logfile = store.docs / "debug-log.md"
        head = "" if logfile.exists() else obsidian.frontmatter_for(store, 9, store.home.name, f"Debug log - {store.home.name}", ["zeus/debug"]) + "# Debug log\n\nEvery problem reported to the debugger, what it found and changed.\n"
        with open(logfile, "a") as f:
            f.write(head + f"\n## {time.strftime('%Y-%m-%d %H:%M')} - {first}\n\n**Report:** {text.strip()[:1500]}\n\n**Result ({status}):** {summary[:1500]}\n\n"
                    f"**Changed:** {', '.join(changed) or 'nothing'}\n\n**Tests after:** {tests or 'not run'}\n\n**Launch check:** {launched or 'not run'}\n")
        if changed:
            store.append_changelog(f"Debug: {first} (changed {', '.join(changed[:8])})")
        store.log(f"debug: {status} ({len(changed)} file(s) changed, tests {tests or 'not run'})")
        store.say("system", "debug", summary[:1200] or ("Done." if status == "done" else "Stopped."), ref=entry_id, status=status)
        log.append(run, "stage_end", stage=9, status="review" if status == "done" else "failed", reason="" if status == "done" else summary[:200], ms=round((time.monotonic() - t0) * 1000), model=model)
        await ctx.emit({"type": "orchestrator", "stage": 9, "status": status, "reason": "" if status == "done" else summary[:200]})
        return next(d for d in state["debug"] if d["id"] == entry_id)

    LAUNCH_ROUNDS = 3
    LAUNCH_ROUNDS = 3

    def _debug_spec(self) -> AgentSpec:
        return AgentSpec(name=DEBUG.agent, system_prompt=SYSTEM_PROMPT, tools=[t for t in ollama_tools() if t["function"]["name"] in DEBUG.tools], persona=DEBUG_PERSONA, allowed=set(DEBUG.tools))

    async def _launch_loop(self, ctx, session: dict, spec: AgentSpec, store: Store, state: dict, log: RunLog, run: str, model: str, text: str, summary: str, st: Stage = DEBUG,
                           lead: str = "You fixed the reported problem, but Zeus-Agent then STARTED the project to confirm it, and it did not come up.") -> tuple[str, str, list[str]]:
        """Start the project as Launch does and see it come up. When it does not, the debugger gets the output and fixes that too, up to LAUNCH_ROUNDS times. Returns (result, summary, files changed here);
        the result is "ok: ...", "failed: ..." or "" when the project is not something Zeus-Agent can start."""
        changed: set[str] = set()
        res: dict = {}
        if launcher.detect(store.root, state.get("launch"))["kind"] == "unknown" and model:      # nothing says how to start it: an agent writes the launcher script
            events = await self._agent_run(ctx, session, spec, "Zeus-Agent cannot tell how to start this project. Write a launcher script run.sh in the project folder that prepares what the program needs "
                                           "(virtual environment, requirements, node_modules) and then starts it (bash run.sh must work from a clean checkout), run it yourself to check it, and report. "
                                           "If the project is a library with nothing to start, say so and write nothing.", st, log, run, model)
            changed |= {str(e["args"].get("path")) for e in events if e.get("type") == "tool_call" and e.get("name") in ("create_file", "edit_file") and isinstance(e.get("args"), dict) and e["args"].get("path")}
        for rnd in range(self.LAUNCH_ROUNDS + 1):
            await ctx.emit({"type": "tool_call", "name": "launch_check", "args": {"reason": "Start the project to confirm it runs" if rnd == 0 else f"Start it again after fix {rnd}"}})
            fixed = launcher.ensure_script(store.root, state.get("launch"))                      # one launch command that prepares the environment, then starts it
            if fixed and fixed != (state.get("launch") or {}):
                store.mutate(state, lambda x: x.update(launch=fixed))
            res = await smoke.check(store.root, state.get("launch"), sandbox=ctx.sandbox)
            if res.get("sandbox_unavailable"):                                                    # not a fault in the project: the sandbox cannot start, and nothing is run without it
                log.append(run, "sandbox_unavailable", stage=st.n, reason=res["detail"][:300])
                return "failed: " + res["detail"], summary, sorted(changed)
            line = f"{res['kind']}: {res['detail']}" + (f" ({res['command']})" if res["command"] else "")
            await ctx.emit({"type": "tool_result", "name": "launch_check", "ok": res["ok"] is not False, "output": (line + "\n" + res["output"])[:2000]})
            log.append(run, "launch", stage=st.n, round=rnd, ok=res["ok"], what=res["kind"], command=res["command"][:200], detail=res["detail"][:300])
            if res["ok"] is not False or rnd == self.LAUNCH_ROUNDS or not model:
                break
            store.log(f"debug: launch check failed ({res['detail'][:100]}), fix round {rnd + 1} of {self.LAUNCH_ROUNDS}")
            prompt = (f"{lead}\nCommand: {res['command']}\nWhat happened: {res['detail']}\n"
                      f"Output:\n{res['output'][-1500:] or '(none)'}\n\nOriginal report:\n{text.strip()[:1500]}\n\nFix this too (a missing virtual environment or dependency, a wrong path or command, a crash). "
                      "Run the command yourself with run_command to see the real error and confirm it. Do not tell the user to run anything; make it work, then report what you changed.")
            events = await self._agent_run(ctx, session, spec, prompt, st, log, run, model)
            more = next((e.get("text", "") for e in reversed(events) if e.get("type") == "assistant_end" and e.get("text")), "").strip()
            if more:
                summary = more
            changed |= {str(e["args"].get("path")) for e in events if e.get("type") == "tool_call" and e.get("name") in ("create_file", "edit_file", "delete_file") and isinstance(e.get("args"), dict) and e["args"].get("path")}
            if any("Permission denied" in str(e.get("output", "")) for e in events if e.get("type") == "tool_result"):
                return "failed: a permission was denied while fixing the launch", summary, sorted(changed)
        if res.get("ok") is None:
            return "", summary, sorted(changed)
        verdict = ("ok: " if res["ok"] else "failed: ") + f"{res['kind']}: {res['detail']}"
        if res["ok"]:
            summary = summary + f"\n\nConfirmed by Zeus-Agent: it started the project ({res['command'] or res['kind']}) and it came up. {res['detail']}."
        else:
            summary = summary + f"\n\nNot confirmed: Zeus-Agent started the project ({res['command']}) and it did not come up. {res['detail']}\n{res['output'][-600:]}"
        return verdict, summary, sorted(changed)

    AUTO_FIXES = 5                                                                     # how many times a stage fixes its own failure before it is handed to a human
    HUMAN = ("A permission was denied", "No way to run the tests", "The sandbox cannot start")                      # these need the user (a decision about permissions, a setting), not another try

    async def _self_heal(self, ctx, session: dict, spec: AgentSpec, prompt: str, st: Stage, log: RunLog, run: str, model: str, store: Store, before: str, previous: str, extra=None) -> tuple[bool, str]:
        """The agentic loop of a phase: run the agent, check what it produced, and when the check fails give the agent the exact failure (and what it tried before) and run it again, until the
        phase's result is right. It stops for the human only when the fault needs them (a denied permission, a setting) or when the same failure comes back after a different try (stalled)."""
        tried: list[str] = []
        ok, reason, events = False, "", []
        change = (store.load()["stages"].get(str(st.n), {}).get("change") or "").strip() if st.n == 5 else ""        # a change request for the building phase: the CODE must change, not only its notes
        fp0 = code_fingerprint(store.root, store.docs_rel) if change else ""
        snap = review.snapshot(store.root, store.docs_rel) if st.n == 5 else {}              # the code as it was: the diff the reviewer reads, and what a broken file is restored from
        reviewed = escalated = False
        base = 0                                                                                # failures before this index belong to an earlier model: the stall count starts again after a switch
        for attempt in range(self.AUTO_FIXES + 1):
            cp = checkpoints.mark(self.engine.db, ctx.session_id)                       # the state of the files before this attempt: what an undo goes back to
            try:
                ctx.require_action = bool(attempt)                                    # a fix must change something: a reply that only says "I will rewrite it" is sent back to do it
                ctx.action_hint = ("Call read_file on the source file the change touches, then edit_file or create_file (overwrite true, complete content) to change it. Do not only write the notes." if attempt and tried and tried[-1].startswith("The change request was not applied") else
                                   (f"Call create_file now with path \"{store.docs_rel}/{st.doc}\", overwrite true and the COMPLETE document." if attempt else ""))
                events = await self._agent_run(ctx, session, spec, prompt if not attempt else prompt + "\n\n" + self._fix_prompt(store, st, previous, reason, events, tried, snap), st, log, run, model)
                ok, reason = self._check(store, st, events, before, previous)
                if ok and st.n == 5 and (bad := broken_files(store.root, store.docs_rel)):          # code that does not even compile is never "done" (a plan or a diagram written into app.py)
                    ok, reason = False, "The code does not compile: " + "; ".join(bad[:3])
                if ok and change and code_fingerprint(store.root, store.docs_rel) == fp0:
                    ok, reason = False, f"The change request was not applied: no source file changed (only the notes). Change request: {change[:300]}"
                if ok and change and not reviewed:                                                  # a second opinion, once: does the diff do what was asked? (never the only gate)
                    reviewed = True
                    verdict = await self._review_change(model, change, review.diff_since(store.root, store.docs_rel, snap))
                    await ctx.emit({"type": "review_verdict", "stage": st.n, "model": model, "applied": verdict[0] if verdict else None, "reason": (verdict[1] if verdict else "no clear verdict")[:300]})
                    if verdict and not verdict[0]:
                        ok, reason = False, f"The change request was not applied completely: {verdict[1]} Change request: {change[:300]}"
                        log.append(run, "review", stage=st.n, applied=False, reason=verdict[1][:300], model=model)
                if ok and extra:
                    why = extra()
                    ok, reason = (False, why) if why else (True, "")
            except Exception as e:  # noqa: BLE001 - a failed model call is a failure to fix, like any other
                ok, reason, events = False, f"{type(e).__name__}: {e}", []
            if ok or reason.startswith(self.HUMAN) or attempt == self.AUTO_FIXES:
                break
            tried.append(reason)
            if reason.startswith("The code does not compile") and attempt < self.AUTO_FIXES:   # an attempt that left broken code is undone: the next one starts from the last working files, not from the damage
                undone = await self.engine.tools.revert_since(ctx, cp, "Undo an attempt that left code that does not compile")
                if undone["restored"] or undone["deleted"]:
                    log.append(run, "undo", stage=st.n, attempt=attempt + 1, restored=undone["restored"], deleted=undone["deleted"], skipped=undone["skipped"])
                    reason += " Your last attempt was undone: the files are back as they were before it (" + ", ".join(undone["restored"] + undone["deleted"])[:200] + ")."
                    await ctx.emit({"type": "notice", "level": "info", "text": f"{st.name}: the attempt left code that does not compile, so it was undone."})
            if self.escalate and not escalated and ((len(tried) >= 2 and tried[-1] == tried[-2]) or len(tried) >= 3):       # the same failure twice, or three failures of any kind: a stronger installed model gets the next tries (unless you pinned this phase's model)
                models = store.load().get("models", {})
                if not (models.get(st.role) or (models.get("coding") if st.role == "review" else None)):
                    try:
                        stronger = await self.escalate(st.role, model)
                    except Exception:  # noqa: BLE001 - without the model list there is nothing to switch to
                        stronger = None
                    if stronger and stronger != model:
                        escalated = True
                        self.engine.db.x("UPDATE sessions SET model=? WHERE id=?", (stronger, session["id"]))
                        session = {**session, "model": stronger}
                        log.append(run, "escalate", stage=st.n, from_model=model, to_model=stronger, reason=reason[:200])
                        store.log(f"{st.name}: the same failure twice with {model}; switching to the stronger model {stronger}")
                        await ctx.emit({"type": "model_escalated", "stage": st.n, "from": model, "to": stronger, "reason": reason[:200]})
                        await ctx.emit({"type": "notice", "level": "info", "text": f"{st.name}: the same failure twice with {model}. Trying the stronger installed model {stronger}."})
                        model, base = stronger, len(tried)                                           # a fresh count for the new model
            if len(tried) - base >= 3 and len(set(tried[-3:])) == 1:                         # the same failure three times in a row: another try of the same kind will not help
                reason += f" (the same failure after {len(tried)} automatic fixes, so it is handed to you)"
                break
            log.append(run, "fix", stage=st.n, round=attempt + 1, reason=reason[:300], model=model)
            await ctx.emit({"type": "fix_round", "stage": st.n, "round": attempt + 1, "max": self.AUTO_FIXES, "reason": reason[:200], "model": model})
            store.log(f"{st.name}: {reason[:160]} - fixing it automatically ({attempt + 1}/{self.AUTO_FIXES})")
            await ctx.emit({"type": "notice", "level": "info", "text": f"{st.name}: {reason[:160]} The agent is fixing it ({attempt + 1}/{self.AUTO_FIXES})."})
        return ok, reason

    async def _review_change(self, model: str, change: str, diff: str) -> tuple[bool, str] | None:
        """(applied, reason) from a model reading the change request and the diff; None when there is no diff to read or the model gave no clear verdict."""
        if not diff.strip() or not model:
            return None
        try:
            return review.parse(await self.engine.provider.chat_once(model, review.prompt(change, diff), 8192, {"temperature": 0.1}))
        except Exception:  # noqa: BLE001 - a soft check never blocks the pipeline by failing
            return None

    @staticmethod
    def _fix_prompt(store: Store, st: Stage, previous: str, reason: str, events: list[dict], tried: list[str], snap: dict[str, str] | None = None) -> str:
        failed = [str(e.get("output", ""))[:240] for e in events if e.get("type") == "tool_result" and not e.get("ok", True)][-3:]
        doc = f"{store.docs_rel}/{st.doc}"
        parts = [f"AUTOMATIC FIX. The check of this phase failed: {reason}"]
        if failed:
            parts.append("Tool errors you got: " + " | ".join(failed))
        if len(tried) > 1:
            parts.append("Earlier failures of this phase: " + " ; ".join(dict.fromkeys(tried[:-1]))[:600] + ". Take a different approach this time.")
        if reason.startswith("The code does not compile"):
            names = [x.split(":", 1)[0] for x in reason.removeprefix("The code does not compile: ").split("; ")]
            parts.append("A source file contains text that is not code (a plan, a list of steps or a diagram was written into it). Write the real code of each broken file with create_file (overwrite true, the COMPLETE file), then run the tests.")
            for n in names:
                if snap and n in snap:
                    parts.append(f"{n} before the change (restore it, then apply the change request properly):\n```\n{snap[n][:6000]}\n```")
            return "\n".join(parts)
        if reason.startswith("The code does not use what the detailed design plans"):
            parts.append("Read the detailed design section for that part (read_file), then write the real files for it (create_file, COMPLETE content), update the build file (Makefile, CMake, requirements) so it compiles and links, build it, and run the program once to check that it starts. "
                         "Keep what already works (the calculation logic and its tests). Update the coding notes so they say what was built.")
            return "\n".join(parts)
        if reason.startswith("The plan is incomplete"):
            parts.append(f"Read {doc} (read_file), add exactly what is missing, with the IDs named above, keep every other line, and write the COMPLETE document with create_file (overwrite true). Do not renumber what exists.")
            return "\n".join(parts)
        if reason.startswith("The change request was not applied completely"):
            parts.append("Your change is INCOMPLETE. Read the files you changed again (read_file), finish what is missing with edit_file or create_file (overwrite true, the COMPLETE new content), keep what already works, and run the tests with run_command.")
            return "\n".join(parts)
        if reason.startswith("The change request was not applied"):
            src = source_files(store.root, store.docs_rel)[:30]
            parts.append("The notes alone are not the change: the PROJECT'S SOURCE FILES must change. Source files: " + (", ".join(src) or "(none yet)") + ". Read the ones this change touches (read_file), then change them: "
                         "edit_file with exact text copied from the file, or create_file with overwrite true and the COMPLETE new content. Only after the code is changed, update the notes. Then run the tests with run_command.")
            return "\n".join(parts)
        how = (f"The document {doc} " + ("exists: read it, then rewrite it COMPLETELY with create_file and overwrite true (keep everything that does not change; do not guess snippets for edit_file)." if (store.root / doc).is_file() else "does not exist: create it with create_file and the COMPLETE content."))
        parts.append(how + " Every required argument of a tool must be present. Fix the cause, not the symptom, make sure the files the phase needs are really on disk, then give a short report. "
                     "Do not ask the user unless you need a decision only they can make about the project itself (its requirements, choices, data, accounts).")
        return "\n".join(parts)

    def _check(self, store: Store, st: Stage, events: list[dict], before: str, previous: str = "") -> tuple[bool, str]:
        end = next((e for e in reversed(events) if e.get("type") == "run_end"), {})
        status = end.get("status", "error")
        nosb = next((e for e in events if e.get("type") == "tool_result" and "the sandbox cannot start" in str(e.get("output", "")).lower()), None)
        if nosb:
            return False, str(nosb["output"]).replace("Blocked: ", "", 1)[:700]
        denied = next((e for e in events if e.get("type") == "tool_result" and "Permission denied" in str(e.get("output", ""))), None)
        if denied:
            return False, "A permission was denied, so the stage stopped: " + str(denied["output"])[:200]
        if status != "completed":
            err = next((e.get("message") for e in reversed(events) if e.get("type") == "error"), "")
            return False, f"The stage did not finish: {REASONS.get(status, status)}." + (f" {err}" if err else "")
        text = store.read_doc(st.doc)
        if not text or len(text.strip()) < 40:
            return False, f"The agent finished without writing {store.docs_rel}/{st.doc}."
        if before and sha(text) == before:
            return False, f"{store.docs_rel}/{st.doc} was not changed."
        if st.code_dir and not files_under(store.root, st.code_dir):
            return False, f"No files were written under {st.code_dir}/."
        if st.n in (1, 2, 4, 6) and (gaps := plancheck.check(st.n, {d: store.read_doc(d) or "" for d in ("01-srs.md", "02-system-spec.md", "04-lld.md", "06-test-plan.md")}, lenient=bool(previous) and not plancheck.ID.search(previous))):
            return False, gaps
        if st.n == 5 and (missing := unmet_toolkits(store.read_doc("04-lld.md") or "", store.root, store.docs_rel)):
            return False, (f"The code does not use what the detailed design plans: {', '.join(missing)}. The design is what the user approved: build it as designed (create the files that use it, add what it needs to the build"
                           " and to the package's dependencies). If it truly cannot be done here, say why in the coding notes and change the design document first; do not swap it for something simpler and carry on.")
        if st.n == 6 and not detect_test_command(store.root, "", text):
            return False, "The tests were written but nothing can run them. " + testcmd.explain_missing(store.root)
        return True, ""

    # ------------------------------------------------------------------ verification and repair
    async def _run_tests(self, ctx, st: Stage, cmd: str, log: RunLog, run: str, rnd: int) -> tuple[bool, str, bool]:
        """(passed, output, denied). The command goes through run_command, so permissions apply."""
        args = {"command": cmd, "reason": "Verification: run the project's real test suite" if rnd == 0 else f"Verification after repair round {rnd}"}
        await ctx.emit({"type": "tool_call", "name": "run_command", "args": args})
        t0 = time.monotonic()
        res = await self.engine.tools.execute(ctx, "run_command", args)
        await ctx.emit({"type": "tool_result", "name": "run_command", "ok": res["ok"], "output": res["output"][:4000]})
        failing = [] if res["ok"] else failing_tests(res["output"])
        log.append(run, "tests", stage=st.n, round=rnd, command=cmd[:200], ok=res["ok"], failing=failing, ms=round((time.monotonic() - t0) * 1000))
        sb = res.get("sandbox")
        if sb:                                                                              # the sandbox the tests ran in, and what it denied (a finding, not a silent failure)
            log.append(run, "sandbox", stage=st.n, backend=sb.get("backend"), network=sb.get("network"), command=cmd[:200], unavailable=bool(sb.get("unavailable")), reached=sb.get("reached", []))
            for f in sb.get("findings", []):
                log.append(run, "sandbox_denied", stage=st.n, command=cmd[:200], finding=f[:300])
        return res["ok"], res["output"], "Permission denied" in res["output"] or "the sandbox cannot start" in res["output"].lower()

    def _write_results(self, store: Store, cmd: str, rounds: list[dict], output: str, passed: bool, stopped: str = "") -> None:
        last_fail = rounds[-1]["failing"]
        lines = ["# Test Results", "", f"Run: {time.strftime('%Y-%m-%d %H:%M:%S')}", "", f"Command: `{cmd}`", "", f"## Verdict: {'PASSED' if passed else 'FAILED'}", ""]
        if not passed:
            lines += ["## Failing tests", ""] + ([f"- `{t}`" for t in last_fail] or ["- (the output did not name them; see the output below)"]) + [""]
        if len(rounds) > 1 or stopped:
            lines += ["## Repair rounds", ""] + [f"- Round {r['round']}: {'passed' if r['ok'] else 'failed (' + str(len(r['failing'])) + ' failing test(s))'}" for r in rounds] + [""]
            if stopped:
                lines += [f"Stopped for human review: {stopped}", ""]
        lines += ["## Output of the last run", "", "```", output[:20000], "```", ""]
        store.write_doc("07-test-results.md", "\n".join(lines))

    async def _verify(self, ctx, session: dict, store: Store, state: dict, log: RunLog, run: str, model: str) -> tuple[bool, str]:
        st = BY_N[7]
        cmd = detect_test_command(store.root, state.get("test_command", ""), store.read_doc("06-test-plan.md"))
        if not cmd:
            return False, testcmd.explain_missing(store.root)
        await ctx.emit({"type": "run_start", "agent": "verifier", "stage": 7})
        rounds: list[dict] = []
        passed, output = False, ""
        stalled, last_sig, stop_why = 0, None, ""
        attempts: list[dict] = []                                                             # what each repair was asked and changed (the next one is told)
        for rnd in range(MAX_REPAIRS + 1):
            ok, output, denied = await self._run_tests(ctx, st, cmd, log, run, rnd)
            if denied:
                await ctx.emit({"type": "run_end", "status": "error", "stage": 7})
                if "the sandbox cannot start" in output.lower():
                    return False, output.replace("Blocked: ", "", 1)[:700]
                return False, "A permission was denied, so the tests were not run: " + output[:200]
            rounds.append({"round": rnd, "ok": ok, "failing": [] if ok else failing_tests(output)})
            if not ok and rnd > 0 and attempts and attempts[-1].get("cp") is not None and attempts[-1].get("changed") and len(rounds[-1]["failing"]) > len(rounds[-2]["failing"]):
                undone = await self.engine.tools.revert_since(ctx, attempts[-1]["cp"], "Undo a repair that made more tests fail")      # worse than before: back to the files of the last round, then run the tests again
                if undone["restored"] or undone["deleted"]:
                    attempts[-1]["undone"] = True
                    log.append(run, "undo", stage=7, round=rnd, restored=undone["restored"], deleted=undone["deleted"], skipped=undone["skipped"], worse=[len(rounds[-2]["failing"]), len(rounds[-1]["failing"])])
                    await ctx.emit({"type": "notice", "level": "info", "text": f"Verification: repair round {rnd} made more tests fail ({len(rounds[-2]['failing'])} to {len(rounds[-1]['failing'])}), so it was undone."})
                    ok, output, denied = await self._run_tests(ctx, st, cmd, log, run, rnd)
                    rounds[-1] = {"round": rnd, "ok": ok, "failing": [] if ok else failing_tests(output), "undone": True}
            if ok:
                passed = True
                break
            sig = signature(output, rounds[-1]["failing"])
            stalled = stalled + 1 if (rnd > 0 and sig == last_sig) else 0                      # the repair changed nothing about what fails
            last_sig = sig
            if rnd == MAX_REPAIRS:
                stop_why = f"the tests still fail after {MAX_REPAIRS} repair rounds (the safety limit)"
            elif stalled >= STALL_LIMIT:
                stop_why = f"the same tests failed the same way after {stalled} repairs in a row, so another try of the same kind would not help"
            elif not model:
                stop_why = "no model is set to repair them"
            self._write_results(store, cmd, rounds, output, False, stopped=stop_why)
            if stop_why:
                break
            log.append(run, "repair", stage=7, round=rnd + 1, tests=rounds[-1]["failing"], model=model)
            await ctx.emit({"type": "fix_round", "stage": 7, "round": rnd + 1, "max": MAX_REPAIRS, "reason": f"{len(rounds[-1]['failing'])} test(s) failing", "model": model})
            store.log(f"Verification: tests failed, repair round {rnd + 1} of {MAX_REPAIRS} ({len(rounds[-1]['failing'])} failing)")
            files = {f: (store.root / f).read_text(errors="replace") for f in failing_files(output, store.root, limit=6 if stalled else 3)}
            query = " ".join(rounds[-1]["failing"]) + " " + output[-1500:]
            spec = "\n\n".join(filter(None, (relevant_section(store.read_doc(d) or "", query) if store.read_doc(d) else "" for d in ("04-lld.md", "01-srs.md"))))
            repair_spec = AgentSpec(name="debugger", system_prompt=SYSTEM_PROMPT, tools=[t for t in ollama_tools() if t["function"]["name"] in CODE_TOOLS],
                                    persona=REPAIR_PERSONA, allowed=set(CODE_TOOLS))
            repair_spec.preset_skills = self.pick_skills(ctx, store, state, 7, " ".join(rounds[-1]["failing"]) + " " + CHANGE_FOCUS)          # a failure: the skills for fixing and for tests
            cp_round = checkpoints.mark(self.engine.db, ctx.session_id)
            events = await self._agent_run(ctx, session, repair_spec, repair_prompt(rnd + 1, cmd, output, rounds[-1]["failing"], files, spec, attempts, stalled), st, log, run, model, {"repair_round": rnd + 1})
            attempts.append({"round": rnd + 1, "cp": cp_round, "failing": rounds[-1]["failing"], "changed": sorted({str(e["args"].get("path")) for e in events if e.get("type") == "tool_call" and e.get("name") in ("create_file", "edit_file", "delete_file") and isinstance(e.get("args"), dict) and e["args"].get("path")})})
            end = next((e for e in reversed(events) if e.get("type") == "run_end"), {})
            if any("Permission denied" in str(e.get("output", "")) for e in events if e.get("type") == "tool_result") or end.get("status") != "completed":
                await ctx.emit({"type": "run_end", "status": "error", "stage": 7})
                return False, "The repair stopped (a permission was denied or the model failed). See the log; the tests are still failing."
        await ctx.emit({"type": "run_end", "status": "completed", "stage": 7})
        if passed:
            self._write_results(store, cmd, rounds, output, True, False)
            verdict, summary, _ = await self._launch_loop(ctx, session, self._debug_spec(), store, state, log, run, model, "", "", BY_N[7],
                                                          "The tests pass, but Zeus-Agent STARTED the project to confirm that it runs, and it did not come up.")
            if verdict:
                with open(store.docs / "07-test-results.md", "a") as f:
                    f.write(f"\n## Launch check\n\n{verdict}\n")
            if verdict.startswith("failed"):
                return False, f"The tests pass, but the project does not start ({verdict[8:]}). {store.docs_rel}/07-test-results.md has the details."
            return True, ""
        n_rep = len(rounds) - 1
        return False, (f"The tests still fail after {n_rep} repair round(s): stopped for human review, {stop_why} ({store.docs_rel}/07-test-results.md lists the failing tests)." if n_rep else
                       f"The tests failed ({store.docs_rel}/07-test-results.md lists the failing tests).")


__all__ = ["Pipeline", "detect_test_command", "ROLES", "can_run", "MAX_REPAIRS"]
