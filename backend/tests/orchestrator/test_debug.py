"""The Debug prompt of the Orchestrator: the user reports an error or a concern, a debugger agent investigates and fixes, the entry keeps the outcome."""
import re
import time

import pytest

from app.modelconnectors.ollama.provider import OllamaProvider
from app.orchestrator.stages import BY_N, DEBUG, debug_prompt
from app.orchestrator.state import Store

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import DOC, approve, orch, run, settle  # noqa: F401


def test_the_debug_prompt_puts_the_report_first_and_what_is_known_after_it():
    p = debug_prompt("Error: Cannot find module './index.js'", {"request": "a shop", "launch_log": "boom at line 3", "test_results": "2 failed", "files": "src/, package.json"},
                     [{"status": "done", "text": "page is blank", "summary": "fixed the route"}])
    assert p.startswith("DEBUG REQUEST from the user") and "Cannot find module" in p and p.index("Cannot find module") < p.index("a shop")
    assert "boom at line 3" in p and "2 failed" in p and "src/, package.json" in p and "[done] page is blank => fixed the route" in p and "do not repeat a fix" in p
    assert "Earlier debug reports" not in debug_prompt("x", {}, [])


def test_the_debugger_has_the_building_tools_and_no_gate():
    assert DEBUG.n == 9 and {"run_command", "edit_file", "execute_code", "delegate_task", "todo"} <= set(DEBUG.tools) and 9 not in BY_N      # (not one of the seven gated stages)


@pytest.fixture
def debugger(orch, monkeypatch):
    """The model answers a debug request by reading the report, fixing src/app.py with edit_file and reporting."""
    seen = []
    inner = OllamaProvider.chat_stream
    state = {"fix": True}

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last.startswith("DEBUG REQUEST"):
            seen.append(last)
            if messages[-1]["role"] != "tool" and state["fix"]:
                yield {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "edit_file", "arguments": {
                    "path": "src/app.py", "old_str": "return a + b", "new_str": "return int(a) + int(b)", "reason": "debug"}}}]}}
            else:
                yield {"message": {"role": "assistant", "content": "Cause: add() did not convert its arguments. Changed src/app.py. Tests pass."}}
            yield {"done": True, "prompt_eval_count": 1, "eval_count": 1}
            return
        if last.startswith("You fixed the reported problem"):                                  # the launch check failed: the debugger fixes that too
            seen.append(last)
            if messages[-1]["role"] != "tool":
                yield {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "create_file", "arguments": {"path": "ready.flag", "content": "x", "reason": "launch"}}}]}}
            else:
                yield {"message": {"role": "assistant", "content": "Created ready.flag so the program starts."}}
            yield {"done": True, "prompt_eval_count": 1, "eval_count": 1}
            return
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)
    orch.debug_prompts, orch.debug_state = seen, state
    return orch


def build(api_):
    for n in range(1, 8):
        run(api_, n)
        approve(api_, n)
    settle(api_)


def wait_debug(api_, status="done"):
    for _ in range(300):
        v = api_.get(f"/api/orchestrator/{api_.pid}/debug").json()
        if not v["running"] and v["entries"] and v["entries"][0]["status"] == status:
            return v
        time.sleep(0.1)
    raise AssertionError(f"the debug run never ended as {status}: {v}")


def test_nothing_to_debug_before_the_project_is_described(debugger):
    other = project(debugger, "undescribed")
    r = debugger.post(f"/api/orchestrator/{other['id']}/debug", json={"text": "it crashes"})
    assert r.status_code == 409 and "Describe the project" in r.json()["detail"]
    assert debugger.get(f"/api/orchestrator/{other['id']}/debug").json()["entries"] == []


def test_a_report_is_investigated_fixed_and_recorded(debugger):
    build(debugger)
    r = debugger.post(f"/api/orchestrator/{debugger.pid}/debug", json={"text": "Error: add('1', '2') returns '12' on the page.\nPlease fix it."})
    assert r.status_code == 200, r.text
    v = wait_debug(debugger)
    e = v["entries"][0]
    assert e["status"] == "done" and "Cause: add()" in e["summary"] and e["files"] == ["src/app.py"] and e["tests"] == "passed"
    assert "int(a) + int(b)" in (debugger.p / "src" / "app.py").read_text()
    sent = debugger.debug_prompts[0]
    assert "returns '12'" in sent and "The project the user asked for" in sent and "Files in the project" in sent
    log = (debugger.p / "docs" / "debug-log.md").read_text()
    assert "# Debug log" in log and "returns '12'" in log and "src/app.py" in log and "Tests after:** passed" in log
    assert "Debug: Error: add" in (debugger.p / "docs" / "CHANGELOG.md").read_text()


def test_the_debugger_starts_the_project_and_fixes_what_stops_it_from_starting(debugger):
    build(debugger)
    debugger.put(f"/api/orchestrator/{debugger.pid}/launch", json={"kind": "terminal", "command": "test -f ready.flag"})   # the program only "starts" when ready.flag exists
    debugger.post(f"/api/orchestrator/{debugger.pid}/debug", json={"text": "Launch failed with exit 127"})
    e = wait_debug(debugger)["entries"][0]
    assert e["status"] == "done" and e["launch"].startswith("ok") and "ready.flag" in e["files"] and "Confirmed by Zeus-Agent" in e["summary"]
    assert any(p.startswith("You fixed the reported problem") for p in debugger.debug_prompts)


def test_the_conversation_continues_and_earlier_findings_are_remembered(debugger):
    build(debugger)
    debugger.post(f"/api/orchestrator/{debugger.pid}/debug", json={"text": "first problem: wrong sum"})
    wait_debug(debugger)
    debugger.debug_state["fix"] = False
    debugger.post(f"/api/orchestrator/{debugger.pid}/debug", json={"text": "second concern: is it safe for big numbers?"})
    v = wait_debug(debugger)
    assert [e["text"][:6] for e in v["entries"]] == ["second", "first "] and v["entries"][0]["files"] == [] and v["entries"][0]["tests"] == ""
    assert "[done] first problem: wrong sum" in debugger.debug_prompts[-1] and "Cause: add()" in debugger.debug_prompts[-1]          # the second run knows what the first one did


def test_only_one_run_at_a_time_and_a_local_caller_only(debugger):
    build(debugger)
    assert debugger.post(f"/api/orchestrator/{debugger.pid}/debug", json={"text": "x"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert debugger.post(f"/api/orchestrator/{debugger.pid}/debug", json={"text": ""}).status_code == 422


def test_a_denied_permission_ends_the_entry_as_failed(debugger):
    build(debugger)
    debugger.put(f"/api/projects/{debugger.pid}/permissions", json={"mode": "read_only"})
    debugger.post(f"/api/orchestrator/{debugger.pid}/debug", json={"text": "fix the sum"})
    e = wait_debug(debugger, "failed")["entries"][0]
    assert e["status"] == "failed" and "permission" in e["summary"].lower()


def test_a_run_that_was_cut_short_is_not_shown_as_running_forever(debugger):
    from app.orchestrator.state import Store
    store = Store(str(debugger.p))
    store.mutate(store.load(), lambda s: s["debug"].append({"id": "old", "text": "x", "status": "running", "summary": "", "files": [], "tests": "", "skills": [], "at": 1, "updated": 1}))
    v = debugger.get(f"/api/orchestrator/{debugger.pid}/debug").json()
    assert v["entries"][0]["status"] == "failed" and "interrupted" in v["entries"][0]["summary"] and v["running"] is False


# ------------------------------------------------------------------ the conversation beside the pipeline
def thread(api_):
    return api_.get(f"/api/orchestrator/{api_.pid}").json()["thread"]


def test_everything_you_send_and_what_comes_back_is_one_conversation(debugger):
    debugger.post(f"/api/orchestrator/{debugger.pid}/setup", json={"request": "a calculator that adds numbers"})
    run(debugger, 1)
    run(debugger, 1, feedback="make the requirements shorter")
    approve(debugger, 1)
    settle(debugger)
    msgs = thread(debugger)
    kinds = [(m["role"], m["kind"]) for m in msgs]
    assert kinds[0] == ("user", "request") and ("user", "feedback") in kinds and ("system", "approved") in kinds
    assert next(m for m in msgs if m["kind"] == "feedback")["text"] == "make the requirements shorter" and next(m for m in msgs if m["kind"] == "feedback")["stage"] == 1
    assert any(m["role"] == "system" and m["kind"] == "stage" and "ready for your review" in m["text"] for m in msgs)
    assert all({"id", "role", "kind", "text", "at"} <= set(m) for m in msgs)


def test_a_change_request_and_a_debug_report_are_messages_too_and_the_result_points_at_its_entry(debugger):
    build(debugger)
    debugger.post(f"/api/orchestrator/{debugger.pid}/change", json={"text": "also support subtraction", "from_stage": 2})
    r = debugger.post(f"/api/orchestrator/{debugger.pid}/debug", json={"text": "the sum is wrong"})
    entry = r.json()["id"]
    wait_debug(debugger)
    msgs = thread(debugger)
    assert any(m["kind"] == "change" and m["text"] == "also support subtraction" for m in msgs)
    asked = next(m for m in msgs if m["kind"] == "debug" and m["role"] == "user")
    answered = next(m for m in msgs if m["kind"] == "debug" and m["role"] == "system")
    assert asked["ref"] == answered["ref"] == entry and "Cause: add()" in answered["text"] and answered["status"] == "done"
    assert msgs.index(asked) < msgs.index(answered)


def test_the_conversation_is_kept_to_the_last_messages(debugger):
    from app.orchestrator.state import Store, THREAD_MAX
    store = Store(str(debugger.p))
    for i in range(THREAD_MAX + 15):
        store.say("user", "note", f"m{i}")
    t = store.load()["thread"]
    assert len(t) == THREAD_MAX and t[-1]["text"] == f"m{THREAD_MAX + 14}" and t[0]["text"] == "m15"
    assert store.say("user", "nonsense", "x")["kind"] == "note"


# ------------------------------------------------------------------ verification repairs until it passes
FOUR = ("from src.app import add\n\n\ndef test_a():\n    assert add(1, 1) == 10\n\n\ndef test_b():\n    assert add(1, 1) == 20\n\n\ndef test_c():\n    assert add(1, 1) == 30\n\n\ndef test_d():\n    assert add(1, 1) == 40\n")


@pytest.fixture
def mender(orch, monkeypatch):
    """The debugger fixes one failing test per repair round (it sets that test's expectation right), so the tests pass only after four repairs."""
    prompts = []
    inner = OllamaProvider.chat_stream

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last.startswith("REPAIR round"):
            if messages[-1]["role"] != "tool":
                prompts.append(last)
                n = int(re.search(r"REPAIR round (\d+)", last).group(1))
                old = f"== {n}0"
                yield {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "edit_file", "arguments": {"path": "tests/test_app.py", "old_str": old, "new_str": "== 2", "reason": "repair"}}}]}}
            else:
                yield {"message": {"role": "assistant", "content": "Fixed one more expectation."}}
            yield {"done": True, "prompt_eval_count": 1, "eval_count": 1}
            return
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)
    orch.repair_prompts = prompts
    return orch


def test_verification_keeps_repairing_while_it_makes_progress_until_the_tests_pass(mender):
    for n in range(1, 7):
        run(mender, n)
        approve(mender, n)
    settle(mender)
    (mender.p / "tests" / "test_app.py").write_text(FOUR)
    store = Store(str(mender.p))
    store.mutate(store.load(), lambda s: s["stages"]["7"].update(status="pending", attempts=0))
    v = run(mender, 7)
    assert v["stages"][6]["status"] == "review" and len(mender.repair_prompts) == 4                                    # four repairs, more than the old limit of two, and then it passed
    assert "Verdict: PASSED" in (mender.p / "docs" / "07-test-results.md").read_text()
    assert "What was tried" not in mender.repair_prompts[0] and "round 3: 2 test(s) failed" in mender.repair_prompts[3] and "you changed tests/test_app.py" in mender.repair_prompts[3]
    assert all("did NOT change" not in p for p in mender.repair_prompts)                                                  # every repair made progress
    rep = mender.get(f"/api/orchestrator/{mender.pid}/runs/{v['current_run']}/report").json()
    assert rep["totals"]["repair_rounds"] == 4
