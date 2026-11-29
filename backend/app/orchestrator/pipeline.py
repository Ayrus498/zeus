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
from .repair import MAX_REPAIRS, failing_files, failing_tests, relevant_section, repair_prompt
from .runlog import RunLog, summarize_args
from . import testcmd
from .stages import BY_N, CODE_TOOLS, PERSONA, ROLES, Stage, build_prompt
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


class Pipeline:
    def __init__(self, engine: AgentEngine):
        self.engine = engine

    def _spec(self, st: Stage) -> AgentSpec:
        return AgentSpec(name=st.agent, system_prompt=SYSTEM_PROMPT, tools=[t for t in ollama_tools() if t["function"]["name"] in st.tools],
                         persona=PERSONA.format(agent=st.agent.replace("-", " ")), allowed=set(st.tools))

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
        entry = dict(state["stages"][str(n)])                                       # how the stage stood when it was asked to run
        change = entry.get("change", "")
        previous = store.read_doc(st.doc) or ""
        before = sha(previous) if previous else ""
        run = self.ensure_run(store, state, "pipeline run")
        log = RunLog(store.dir)
        self._mark(store, state, n, status="running", reason="", attempts=entry["attempts"] + 1)
        log.append(run, "stage_start", stage=n, agent=st.agent, model=model, attempt=entry["attempts"] + 1, role=st.role)
        store.log(f"stage {n} {st.name}: started (attempt {entry['attempts'] + 1}, agent {st.agent}, model {model or 'none'}, run {run})")
        t0 = time.monotonic()
        try:
            if n == 7:
                ok, reason = await self._verify(ctx, session, store, state, log, run, model)
            else:
                docs = {name: store.read_doc(name) or "" for name in st.reads}
                prompt = build_prompt(st, state.get("request", ""), docs, previous if change or feedback or entry["status"] == "stale" else "", change, feedback, store.docs_rel)
                events = await self._agent_run(ctx, session, self._spec(st), prompt, st, log, run, model)
                ok, reason = self._check(store, st, events, before)
        except Exception as e:  # noqa: BLE001 - the run reports its own error; the stage records it
            ok, reason = False, f"{type(e).__name__}: {e}"
        status = "review" if ok else "failed"
        if ok:
            self._mark(store, state, n, status="review", reason="", change="", attempts=0)
            store.log(f"stage {n} {st.name}: document ready for review ({st.doc})")
            if change:
                store.append_changelog(f"Stage {n} ({st.name}): updated {store.docs_rel}/{st.doc}")
        else:
            config_problem = reason.startswith("No way to run the tests")                    # fixed by a setting, not by trying again: it does not count towards the limit
            self._mark(store, state, n, status="failed", reason=reason, **({"attempts": 0} if config_problem else {}))
            store.log(f"stage {n} {st.name}: FAILED - {reason}")
        log.append(run, "stage_end", stage=n, status=status, reason=reason, ms=round((time.monotonic() - t0) * 1000), model=model)
        await ctx.emit({"type": "orchestrator", "stage": n, "status": status, "reason": reason if not ok else ""})
        return state["stages"][str(n)]

    def _check(self, store: Store, st: Stage, events: list[dict], before: str) -> tuple[bool, str]:
        end = next((e for e in reversed(events) if e.get("type") == "run_end"), {})
        status = end.get("status", "error")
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
        return res["ok"], res["output"], "Permission denied" in res["output"]

    def _write_results(self, store: Store, cmd: str, rounds: list[dict], output: str, passed: bool, stopped: bool) -> None:
        last_fail = rounds[-1]["failing"]
        lines = ["# Test Results", "", f"Run: {time.strftime('%Y-%m-%d %H:%M:%S')}", "", f"Command: `{cmd}`", "", f"## Verdict: {'PASSED' if passed else 'FAILED'}", ""]
        if not passed:
            lines += ["## Failing tests", ""] + ([f"- `{t}`" for t in last_fail] or ["- (the output did not name them; see the output below)"]) + [""]
        if len(rounds) > 1 or stopped:
            lines += ["## Repair rounds", ""] + [f"- Round {r['round']}: {'passed' if r['ok'] else 'failed (' + str(len(r['failing'])) + ' failing test(s))'}" for r in rounds] + [""]
            if stopped:
                lines += [f"Stopped after {MAX_REPAIRS} repair rounds for human review.", ""]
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
        for rnd in range(MAX_REPAIRS + 1):
            ok, output, denied = await self._run_tests(ctx, st, cmd, log, run, rnd)
            if denied:
                await ctx.emit({"type": "run_end", "status": "error", "stage": 7})
                return False, "A permission was denied, so the tests were not run: " + output[:200]
            rounds.append({"round": rnd, "ok": ok, "failing": [] if ok else failing_tests(output)})
            if ok:
                passed = True
                break
            self._write_results(store, cmd, rounds, output, False, stopped=rnd == MAX_REPAIRS)
            if rnd == MAX_REPAIRS:
                break
            if not model:
                break
            log.append(run, "repair", stage=7, round=rnd + 1, tests=rounds[-1]["failing"], model=model)
            store.log(f"stage 7 Verification: tests failed, repair round {rnd + 1} of {MAX_REPAIRS} ({len(rounds[-1]['failing'])} failing)")
            files = {f: (store.root / f).read_text(errors="replace") for f in failing_files(output, store.root)}
            query = " ".join(rounds[-1]["failing"]) + " " + output[-1500:]
            spec = "\n\n".join(filter(None, (relevant_section(store.read_doc(d) or "", query) if store.read_doc(d) else "" for d in ("04-lld.md", "01-srs.md"))))
            repair_spec = AgentSpec(name="debugger", system_prompt=SYSTEM_PROMPT, tools=[t for t in ollama_tools() if t["function"]["name"] in CODE_TOOLS],
                                    persona=REPAIR_PERSONA, allowed=set(CODE_TOOLS))
            events = await self._agent_run(ctx, session, repair_spec, repair_prompt(rnd + 1, cmd, output, rounds[-1]["failing"], files, spec), st, log, run, model, {"repair_round": rnd + 1})
            end = next((e for e in reversed(events) if e.get("type") == "run_end"), {})
            if any("Permission denied" in str(e.get("output", "")) for e in events if e.get("type") == "tool_result") or end.get("status") != "completed":
                await ctx.emit({"type": "run_end", "status": "error", "stage": 7})
                return False, "The repair stopped (a permission was denied or the model failed). See the log; the tests are still failing."
        await ctx.emit({"type": "run_end", "status": "completed", "stage": 7})
        if passed:
            self._write_results(store, cmd, rounds, output, True, False)
            return True, ""
        n_rep = len(rounds) - 1
        return False, (f"The tests still fail after {n_rep} repair round(s): stopped for human review ({store.docs_rel}/07-test-results.md lists the failing tests)." if n_rep else
                       f"The tests failed ({store.docs_rel}/07-test-results.md lists the failing tests).")


__all__ = ["Pipeline", "detect_test_command", "ROLES", "can_run", "MAX_REPAIRS"]
