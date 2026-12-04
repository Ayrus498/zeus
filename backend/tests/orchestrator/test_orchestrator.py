"""The Orchestrator pipeline: stage data, gates, approvals, failures with reasons, change requests, and the real test runner in verification."""
import json
import re
import sys
import time

import pytest

from app.modelconnectors.ollama.provider import OllamaProvider
from app.orchestrator.pipeline import detect_test_command
from app.orchestrator.stages import BY_N, STAGES, build_prompt
from app.orchestrator.state import MAX_ATTEMPTS, Store, can_run

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401  (the scripted Ollama fixture)

DOC = ("# Title\n\n" + "A real document with enough words in it to count as written. " * 3
       + "\n\n- FR-1: When the user asks, the system shall answer.\n  Acceptance: Given a running program, when asked, then it answers.\n- TC-1 | FR-1 | ask it | it answers\n")


# ------------------------------------------------------------------ pure parts
def test_seven_stages_in_order_each_with_its_document():
    assert [s.n for s in STAGES] == [1, 2, 3, 4, 5, 6, 7]
    assert [s.doc for s in STAGES] == ["01-srs.md", "02-system-spec.md", "03-hld.md", "04-lld.md", "05-coding-notes.md", "06-test-plan.md", "07-test-results.md"]
    assert BY_N[5].code_dir == "src" and BY_N[6].code_dir == "tests"
    assert "write_file" not in {t for s in STAGES for t in s.tools} and "delete_file" not in {t for s in STAGES for t in s.tools}


def test_a_stage_is_given_only_the_documents_it_needs():
    docs = {name: f"CONTENT OF {name}" for s in STAGES for name in s.reads}
    p = build_prompt(BY_N[4], "build a todo app", docs)
    assert "CONTENT OF 03-hld.md" in p and "CONTENT OF 02-system-spec.md" in p and "CONTENT OF 01-srs.md" in p       # (the requirements: the test case plan is designed from them)
    assert "05-coding-notes" not in p
    assert "docs/04-lld.md" in p and "build a todo app" in p


def test_change_and_feedback_reach_the_prompt():
    p = build_prompt(BY_N[1], "x", {}, previous="OLD DOC", change="add dark mode", feedback="shorter please")
    assert "OLD DOC" in p and "add dark mode" in p and "shorter please" in p


def test_gates(tmp_path):
    st = Store(str(tmp_path)).fresh()
    assert can_run(st, 1) is None and "Approve Requirements" in can_run(st, 2)
    st["stages"]["1"]["status"] = "approved"
    assert can_run(st, 2) is None
    st["stages"]["2"].update(status="failed", attempts=MAX_ATTEMPTS)
    assert "failed 3 times" in can_run(st, 2)                                                   # the automatic chain stops there...
    assert can_run(st, 2, manual=True) is None                                                   # ...but you can always try again yourself
    st["stages"]["2"]["status"] = "running"
    assert "already running" in can_run(st, 2)


def test_state_round_trips_and_approved_document_changes_send_it_back(tmp_path):
    store = Store(str(tmp_path))
    store.write_doc("01-srs.md", DOC)
    st = store.load()
    from app.orchestrator.state import sha
    st["stages"]["1"].update(status="approved", approved_sha=sha(DOC))
    store.write_doc("02-system-spec.md", DOC)
    st["stages"]["2"].update(status="approved", approved_sha=sha(DOC))
    store.save(st)
    assert store.reconcile(store.load())["stages"]["1"]["status"] == "approved"
    store.write_doc("01-srs.md", DOC + "\nedited")
    again = store.reconcile(store.load())
    assert again["stages"]["1"]["status"] == "review" and again["stages"]["2"]["status"] == "stale"      # what was built on it is stale
    assert store.load()["stages"]["1"]["status"] == "review"                                              # and that was saved
    assert (tmp_path / ".zeus" / ".gitignore").read_text() == "*\n"


def test_test_command_detection(tmp_path):
    assert detect_test_command(tmp_path) is None
    assert detect_test_command(tmp_path, " make check ") == "make check"
    (tmp_path / "go.mod").write_text("module x")
    assert detect_test_command(tmp_path) == "go test ./..."
    (tmp_path / "package.json").write_text('{"scripts": {"test": "vitest"}}')
    assert detect_test_command(tmp_path) == "npm test --silent"
    other = tmp_path / "py"
    (other / "tests").mkdir(parents=True)
    (other / "tests" / "test_a.py").write_text("def test_a(): pass")
    assert detect_test_command(other).endswith("-m pytest -q")


# ------------------------------------------------------------------ through the API with a scripted model
@pytest.fixture
def orch(api, monkeypatch):
    """A project in trusted mode, and a model that writes the document of whatever stage it is asked for (a stage-aware script)."""
    behaviour = {"skip_doc": False, "tests_pass": True, "repairs": False}

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        m = re.search(r"STAGE (\d) of 7", last)
        if "REPAIR round" in last and messages[-1]["role"] != "tool" and behaviour["repairs"]:                # the debugger: fix the wrong expectation
            yield {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "edit_file", "arguments": {
                "path": "tests/test_app.py", "old_str": "== 3", "new_str": "== 2", "reason": "repair"}}}]}}
        elif m and messages[-1]["role"] != "tool" and not behaviour["skip_doc"]:
            n = int(m.group(1))
            doc = re.search(r"Write the document at (docs/[\w./-]+?\.md)", last).group(1)
            change = re.search(r"CHANGE REQUEST[^\n]*\n(.*)", last)
            files = [(doc, DOC + f" stage {n}")]
            if n == 5:
                files.append(("src/app.py", "def add(a, b):\n    return a + b\n"))
            if n == 6:
                files.append(("tests/test_app.py", "from src.app import add\n\n\ndef test_add():\n    assert add(1, 1) == %s\n" % ("2" if behaviour["tests_pass"] else "3")))
            calls = []
            for f, c in files:
                if (api.p / f).exists() and f.startswith("src/") and behaviour.get("notes_only"):
                    continue
                if (api.p / f).exists() and f.startswith("src/"):                              # the code changes too (a change request that only rewrites the notes is not accepted)
                    calls.append({"function": {"name": "create_file", "arguments": {"path": f, "content": c + "# " + (change.group(1) if change else "redo") + "\n", "overwrite": True, "reason": "update"}}})
                elif (api.p / f).exists():                                                      # an update: edit the heading (create_file never overwrites)
                    calls.append({"function": {"name": "edit_file", "arguments": {"path": f, "old_str": "# Title", "new_str": "# Title CHANGE: " + (change.group(1) if change else "redo"), "reason": "update"}}})
                else:
                    calls.append({"function": {"name": "create_file", "arguments": {"path": f, "content": c, "reason": "stage"}}})
            yield {"message": {"role": "assistant", "content": "", "tool_calls": calls}}
        else:
            yield {"message": {"role": "assistant", "content": "Done."}}
        yield {"done": True, "prompt_eval_count": 10, "eval_count": 5, "eval_duration": 50_000_000}

    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)
    p = project(api, "orchproj")
    api.put(f"/api/projects/{p['id']}/permissions", json={"mode": "trusted", "custom": {}})
    api.p = __import__("pathlib").Path(p["path"])
    api.pid = p["id"]
    api.behaviour = behaviour
    api.put(f"/api/orchestrator/{p['id']}/setup", json={"request": "A tiny adder library", "models": {"coding": MODEL},
                                                         "test_command": f"{sys.executable} -m pytest -q tests"})
    return api


def run(api, n, feedback="", expect=200):
    r = api.post(f"/api/orchestrator/{api.pid}/stages/{n}/run", json={"feedback": feedback})
    if r.status_code == 409 and "already running" in r.text and expect == 200:                 # approving the stage before already started this one: wait for it
        r = type("R", (), {"status_code": 200})()
    assert r.status_code == expect, r.text
    if expect != 200:
        return r
    for _ in range(300):
        v = api.get(f"/api/orchestrator/{api.pid}").json()
        if not v["running"] and v["stages"][n - 1]["status"] != "running":
            return v
        time.sleep(0.1)
    raise AssertionError("stage did not finish")


def settle(api):
    """Wait until nothing is running (approving a stage starts the next one by itself)."""
    for _ in range(300):
        v = api.get(f"/api/orchestrator/{api.pid}").json()
        if not v["running"] and not any(s["status"] == "running" for s in v["stages"]):
            return v
        time.sleep(0.1)
    raise AssertionError("still running")


def approve(api, n):
    r = api.post(f"/api/orchestrator/{api.pid}/stages/{n}/approve")
    assert r.status_code == 200, r.text
    return r.json()


def test_a_scratch_chat_has_no_orchestrator(api):
    s = api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()
    assert api.get(f"/api/orchestrator/{s['project_id']}").status_code == 400


def test_fresh_pipeline_view(orch):
    v = orch.get(f"/api/orchestrator/{orch.pid}").json()
    assert [s["status"] for s in v["stages"]] == ["pending"] * 7 and v["request"] == "A tiny adder library"
    assert v["models"] == {"coding": MODEL} and v["stages"][0]["model"] == MODEL and v["stages"][0]["blocked"] is None
    assert "Approve Requirements" in v["stages"][1]["blocked"]
    assert orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"models": {"bogus": "m"}}).status_code == 400


def test_a_stage_cannot_start_before_the_previous_one_is_approved(orch):
    assert "Approve Requirements" in run(orch, 2, expect=409).json()["detail"]
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"request": ""})
    assert "Describe what to build" in run(orch, 1, expect=400).json()["detail"]


def test_stage_one_writes_its_document_and_waits_for_approval(orch):
    v = run(orch, 1)
    s1 = v["stages"][0]
    assert s1["status"] == "review", s1["reason"]
    assert s1["exists"] and "# Title" in (orch.p / "docs" / "01-srs.md").read_text()
    assert v["stages"][1]["blocked"] and "Approve Requirements" in v["stages"][1]["blocked"]
    assert orch.get(f"/api/orchestrator/{orch.pid}/docs/1").json()["exists"] is True
    assert approve(orch, 1)["stages"][0]["status"] == "approved"
    assert (orch.p / ".zeus" / "orchestrator" / "state.json").exists()
    log = (orch.p / ".zeus" / "orchestrator" / "runs.log").read_text()
    assert "Requirements: started" in log and "document ready for review" in log and "approved" in log      # a readable trail


def test_approving_something_not_in_review_is_refused(orch):
    assert orch.post(f"/api/orchestrator/{orch.pid}/stages/1/approve").status_code == 409


def test_editing_an_approved_document_needs_a_new_approval_and_makes_later_stages_stale(orch):
    run(orch, 1); approve(orch, 1); run(orch, 2); approve(orch, 2)
    v = orch.put(f"/api/orchestrator/{orch.pid}/docs/1", json={"text": DOC + "\nmy own edit"}).json()
    assert v["stages"][0]["status"] == "review" and v["stages"][1]["status"] == "stale"
    assert "Approve Requirements" in orch.post(f"/api/orchestrator/{orch.pid}/stages/2/run", json={}).json()["detail"]


def test_a_stage_that_writes_nothing_fails_with_the_reason_and_stops_after_repeated_failures(orch):
    orch.behaviour["skip_doc"] = True
    v = run(orch, 1)
    assert v["stages"][0]["status"] == "failed" and "without writing docs/01-srs.md" in v["stages"][0]["reason"]
    run(orch, 1); run(orch, 1)
    v = run(orch, 1)                                                                          # a fourth try is allowed: the button is never dead
    assert v["stages"][0]["status"] == "failed" and v["stages"][0]["blocked"] is None and v["stages"][0]["attempts"] == 4
    orch.behaviour["skip_doc"] = False
    assert run(orch, 1)["stages"][0]["status"] == "review"                                     # and it works once the cause is fixed
    assert run(orch, 1)["stages"][0]["attempts"] == 0


def test_a_denied_permission_stops_the_stage_with_that_reason(orch):
    orch.put(f"/api/projects/{orch.pid}/permissions", json={"mode": "read_only", "custom": {}})
    v = run(orch, 1)
    assert v["stages"][0]["status"] == "failed" and "permission" in v["stages"][0]["reason"].lower()


def test_the_whole_pipeline_to_passing_tests(orch):
    for n in range(1, 7):
        v = run(orch, n)
        assert v["stages"][n - 1]["status"] == "review", (n, v["stages"][n - 1])
        approve(orch, n)
    assert (orch.p / "src" / "app.py").exists() and (orch.p / "tests" / "test_app.py").exists()
    v = run(orch, 7)
    assert v["stages"][6]["status"] == "review", v["stages"][6]["reason"]
    results = (orch.p / "docs" / "07-test-results.md").read_text()
    assert "Verdict: PASSED" in results and "pytest" in results                              # from the real runner
    approve(orch, 7)
    assert all(s["status"] == "approved" for s in orch.get(f"/api/orchestrator/{orch.pid}").json()["stages"])


def test_verification_stops_for_a_human_when_repairs_change_nothing(orch):
    orch.behaviour["tests_pass"] = False                                                       # and the debugger cannot fix it (it does nothing)
    for n in range(1, 7):
        run(orch, n); approve(orch, n)
    v = run(orch, 7)
    assert v["stages"][6]["status"] == "failed" and "after 2 repair round" in v["stages"][6]["reason"] and "human review" in v["stages"][6]["reason"]
    doc = (orch.p / "docs" / "07-test-results.md").read_text()
    assert "Verdict: FAILED" in doc and "test_add" in doc and "Stopped for human review: the same tests failed the same way after 2 repairs in a row" in doc


def test_verification_without_a_test_runner_says_so(orch):
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"test_command": ""})
    for n in range(1, 6):
        run(orch, n); approve(orch, n)
    run(orch, 6)
    (orch.p / "tests").rename(orch.p / "specs")                                               # approving 6 starts verification by itself: take the tests away first
    approve(orch, 6)
    v = settle(orch)
    assert v["stages"][6]["status"] == "failed" and "No way to run the tests was found" in v["stages"][6]["reason"]


def test_a_change_request_updates_the_changelog_and_marks_the_stages_stale(orch):
    for n in range(1, 4):
        run(orch, n); approve(orch, n)                                                         # (approving 3 starts stage 4, which waits for approval)
    settle(orch)
    assert orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "add subtract", "from_stage": 5}).status_code == 409      # nothing done there yet
    v = orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "support subtraction too", "from_stage": 2}).json()
    assert [s["status"] for s in v["stages"]] == ["approved", "stale", "stale", "stale", "pending", "pending", "pending"]
    assert "support subtraction too" in (orch.p / "docs" / "CHANGELOG.md").read_text() and v["changelog"] is True
    v = run(orch, 2)                                                                          # it updates the document with the change in front of it
    assert v["stages"][1]["status"] == "review", v["stages"][1]["reason"]
    assert "CHANGE: support subtraction too" in (orch.p / "docs" / "02-system-spec.md").read_text()
    approve(orch, 2)                                                                          # approving starts the next stage, which was stale, and it is redone with the change
    v = settle(orch)
    assert v["stages"][2]["status"] == "review" and "CHANGE: support subtraction too" in (orch.p / "docs" / "03-hld.md").read_text()


def test_stop_marks_the_stage_failed(orch, monkeypatch):
    async def slow(self, model, messages, tools, num_ctx, options=None, think=None):
        import asyncio
        await asyncio.sleep(30)
        yield {"done": True}
    monkeypatch.setattr(OllamaProvider, "chat_stream", slow)
    r = orch.post(f"/api/orchestrator/{orch.pid}/stages/1/run", json={})
    sid = r.json()["session_id"]
    with orch.websocket_connect(f"/ws/sessions/{sid}") as ws:
        ws.receive_json()
        ws.send_json({"type": "stop"})
        for _ in range(40):
            if ws.receive_json().get("type") == "run_end":
                break
    time.sleep(0.3)
    s1 = orch.get(f"/api/orchestrator/{orch.pid}").json()["stages"][0]
    assert s1["status"] == "failed" and "stopped" in s1["reason"].lower()


# ------------------------------------------------------------------ auto proceed
def test_approving_a_stage_starts_the_next_one_by_itself(orch):
    run(orch, 1)
    approve(orch, 1)                                                                          # no click on "Run" for stage 2
    v = settle(orch)
    assert v["stages"][0]["status"] == "approved" and v["stages"][1]["status"] == "review" and (orch.p / "docs" / "02-system-spec.md").exists()
    assert v["stages"][2]["status"] == "pending"                                              # and it stops there, waiting for the approval of stage 2
    assert v["auto_proceed"] is False


def test_with_auto_proceed_the_whole_pipeline_runs_without_waiting_for_approval(orch):
    v = orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": True}).json()
    assert v["auto_proceed"] is True
    assert orch.post(f"/api/orchestrator/{orch.pid}/stages/1/run", json={}).status_code == 200
    v = settle(orch)
    assert [s["status"] for s in v["stages"]] == ["approved"] * 7, [(s["n"], s["status"], s["reason"]) for s in v["stages"]]
    assert "Verdict: PASSED" in (orch.p / "docs" / "07-test-results.md").read_text()
    events = [json.loads(l) for l in (orch.p / ".zeus" / "orchestrator" / "runs" / f"{v['current_run']}.jsonl").read_text().splitlines()]
    approvals = [e for e in events if e["kind"] == "approved"]
    assert [e["stage"] for e in approvals] == [1, 2, 3, 4, 5, 6, 7] and all(e["auto"] for e in approvals)
    assert "approved automatically" in (orch.p / ".zeus" / "orchestrator" / "runs.log").read_text()
    assert orch.get(f"/api/orchestrator/{orch.pid}").json()["auto_proceed"] is True            # saved with the project


def test_auto_proceed_stops_at_a_failure_and_keeps_what_was_approved(orch):
    orch.behaviour["tests_pass"] = False
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": True})
    orch.post(f"/api/orchestrator/{orch.pid}/stages/1/run", json={})
    v = settle(orch)
    assert [s["status"] for s in v["stages"]] == ["approved"] * 6 + ["failed"] and "human review" in v["stages"][6]["reason"]


def test_auto_proceed_stops_when_a_stage_is_denied_a_permission(orch):
    orch.put(f"/api/projects/{orch.pid}/permissions", json={"mode": "read_only", "custom": {}})
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": True})
    orch.post(f"/api/orchestrator/{orch.pid}/stages/1/run", json={})
    v = settle(orch)
    assert v["stages"][0]["status"] == "failed" and [s["status"] for s in v["stages"][1:]] == ["pending"] * 6


def test_turning_auto_proceed_on_releases_a_document_that_is_waiting(orch):
    run(orch, 1)
    assert orch.get(f"/api/orchestrator/{orch.pid}").json()["stages"][0]["status"] == "review"
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": True})              # nothing to wait for any more
    v = settle(orch)
    assert [s["status"] for s in v["stages"]] == ["approved"] * 7


def test_turning_it_off_again_waits_for_approval(orch):
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": True})
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": False})
    run(orch, 1)
    v = settle(orch)
    assert v["stages"][0]["status"] == "review" and v["stages"][1]["status"] == "pending"


def test_settings_changed_while_a_stage_runs_are_not_lost(orch, monkeypatch):
    import asyncio
    from app.modelconnectors.ollama.provider import OllamaProvider
    gate = {"open": False}

    async def slow(self, model, messages, tools, num_ctx, options=None, think=None):
        while not gate["open"]:
            await asyncio.sleep(0.05)
        yield {"message": {"role": "assistant", "content": "Done."}}
        yield {"done": True}
    monkeypatch.setattr(OllamaProvider, "chat_stream", slow)
    orch.post(f"/api/orchestrator/{orch.pid}/stages/1/run", json={})
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": True, "test_command": "make check"})   # while stage 1 is running
    gate["open"] = True
    settle(orch)
    v = orch.get(f"/api/orchestrator/{orch.pid}").json()
    assert v["auto_proceed"] is True and v["test_command"] == "make check"                      # the run did not write an old copy over them


def test_pending_approvals_are_listed_per_project(orch):
    first = orch.get("/api/orchestrator/pending").json()["projects"]
    assert first == {str(orch.pid): {"review": [], "running": False, "permissions": 0, "pipelines": {"main": {"review": [], "running": False, "permissions": 0}}}}      # its pipeline is set up, nothing waits
    plain = project(orch, "plain")                                                             # a project that never used the Orchestrator is not listed
    assert str(plain["id"]) not in orch.get("/api/orchestrator/pending").json()["projects"]
    run(orch, 1)
    other = project(orch, "other")
    orch.put(f"/api/orchestrator/{other['id']}/setup", json={"request": "x"})                  # a pipeline with nothing waiting
    got = orch.get("/api/orchestrator/pending").json()["projects"]
    assert got[str(orch.pid)]["review"] == [1] and got[str(orch.pid)]["running"] is False and got[str(other["id"])]["review"] == []
    approve(orch, 1)
    settle(orch)
    assert orch.get("/api/orchestrator/pending").json()["projects"][str(orch.pid)]["review"] == [2]


def test_tests_that_nothing_can_run_fail_stage_six_with_a_fix(orch, monkeypatch):
    from app.modelconnectors.ollama.provider import OllamaProvider
    inner = OllamaProvider.chat_stream

    async def js_tests(self, model, messages, tools, num_ctx, options=None, think=None):          # the tester writes JavaScript tests and no way to run them
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if "STAGE 6 of 7" in last and messages[-1]["role"] != "tool":
            calls = [{"function": {"name": "create_file", "arguments": {"path": "docs/06-test-plan.md", "content": DOC, "reason": "s"}}},
                     {"function": {"name": "create_file", "arguments": {"path": "tests/a.test.js", "content": "describe('a', () => {})", "reason": "s"}}}]
            yield {"message": {"role": "assistant", "content": "", "tool_calls": calls}}
            yield {"done": True, "prompt_eval_count": 1, "eval_count": 1}
            return
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    monkeypatch.setattr(OllamaProvider, "chat_stream", js_tests)
    for n in range(1, 5):
        run(orch, n); approve(orch, n)
    run(orch, 5)
    approve(orch, 5)                                                                          # starts stage 6
    v = settle(orch)
    assert v["stages"][5]["status"] == "failed" and "nothing can run them" in v["stages"][5]["reason"] and "Settings" in v["stages"][5]["reason"]
    from app.orchestrator.testcmd import detect
    assert detect(orch.p, f"{sys.executable} -c 'print(1)'")                                  # with a command set, the tests can be run


def test_a_missing_test_runner_does_not_use_up_attempts(orch):
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"test_command": ""})
    for n in range(1, 6):
        run(orch, n); approve(orch, n)
    run(orch, 6)
    (orch.p / "tests").rename(orch.p / "specs")                                               # approving 6 starts verification by itself: take the tests away first
    approve(orch, 6)
    v = settle(orch)
    assert v["stages"][6]["status"] == "failed" and v["stages"][6]["attempts"] == 0 and "No way to run the tests was found" in v["stages"][6]["reason"]
    for _ in range(4):                                                                        # it can be tried again and again: the fix is a setting, not another attempt
        v = run(orch, 7)
    assert v["stages"][6]["attempts"] == 0 and v["stages"][6]["blocked"] is None


def test_the_documents_that_exist_are_listed_and_readable(orch):
    assert orch.get(f"/api/orchestrator/{orch.pid}/files").json() == {"files": []}
    run(orch, 1)
    approve(orch, 1)
    settle(orch)
    orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "tweak the wording", "from_stage": 1})        # writes CHANGELOG.md
    (orch.p / "docs" / "notes.md").write_text("# my notes")
    (orch.p / "docs" / "image.png").write_bytes(b"x")
    files = orch.get(f"/api/orchestrator/{orch.pid}/files").json()["files"]
    by = {f["name"]: f for f in files}
    assert [f["name"] for f in files] == sorted(by) and "image.png" not in by                         # Markdown only, sorted
    assert by["01-srs.md"]["kind"] == "stage" and by["01-srs.md"]["stage"] == 1 and by["01-srs.md"]["stage_name"] == "Requirements" and by["01-srs.md"]["size"] > 0
    assert by["CHANGELOG.md"]["kind"] == "changelog" and by["notes.md"]["kind"] == "other" and by["notes.md"]["stage"] is None
    assert orch.get(f"/api/orchestrator/{orch.pid}/file", params={"name": "CHANGELOG.md"}).json()["text"].split("---\n", 2)[-1].lstrip().startswith("# Changelog")
    for bad in ("../state.json", "a/b.md", "notes.txt", ".hidden.md"):
        assert orch.get(f"/api/orchestrator/{orch.pid}/file", params={"name": bad}).status_code == 400
    assert orch.get(f"/api/orchestrator/{orch.pid}/file", params={"name": "nope.md"}).status_code == 404
