"""Debugging generated code (repair rounds), the run log, the analyzer report and change requests."""
import json

from app.orchestrator.repair import failing_files, failing_tests, relevant_section, repair_prompt
from app.orchestrator.runlog import RunLog, build_report, report_markdown, stage_timeline, summarize_args
from app.orchestrator.stages import suggest_from_stage

from ..api.scripted_ollama import api  # noqa: F401  (the scripted Ollama fixture)
from .test_orchestrator import DOC, approve, orch, run  # noqa: F401  (the staged scripted model)

PYTEST_OUT = """============ FAILURES ============
____________ test_add ____________
tests/test_app.py:5: in test_add
    assert add(1, 1) == 3
E   assert 2 == 3
src/app.py:2: ...
====== short test summary info ======
FAILED tests/test_app.py::test_add - assert 2 == 3
FAILED tests/test_app.py::test_sub
1 failed, 1 passed in 0.02s
"""


# ------------------------------------------------------------------ pure parts
def test_failing_tests_from_pytest_go_and_jest_output():
    assert failing_tests(PYTEST_OUT) == ["tests/test_app.py::test_add", "tests/test_app.py::test_sub"]
    assert failing_tests("--- FAIL: TestAdd (0.00s)\n--- FAIL: TestSub (0.00s)\nFAIL") == ["TestAdd", "TestSub"]
    assert failing_tests("  ● adds numbers\n  ✕ subtracts (3 ms)\n") == ["adds numbers", "subtracts"]
    assert failing_tests("everything fine") == []


def test_failing_files_are_those_named_in_the_output_and_present(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text("t")
    (tmp_path / "src" / "app.py").write_text("a")
    assert failing_files(PYTEST_OUT + "ghost/none.py:1\n/usr/lib/python3/site-packages/x.py:3", tmp_path) == ["tests/test_app.py", "src/app.py"]


def test_the_relevant_section_is_the_one_about_the_failure():
    doc = "# LLD\n\n## Adder\nadd(a, b) returns the sum.\n\n## Divider\ndivide(a, b) raises on zero.\n"
    assert "divide(a, b)" in relevant_section(doc, "tests/test_calc.py::test_divide_by_zero raises")
    assert relevant_section(doc, "zzz") == doc


def test_the_repair_prompt_carries_the_failure_the_file_and_the_spec():
    p = repair_prompt(1, "pytest -q", PYTEST_OUT, ["tests/test_app.py::test_add"], {"src/app.py": "def add(a,b): return a-b"}, "add returns the sum")
    assert "REPAIR round 1 (the loop repeats until the tests pass; it gives up after 12 rounds)" in p and "What was tried" not in p and "did NOT change" not in p and "test_add" in p and "def add(a,b): return a-b" in p and "add returns the sum" in p and "smallest change" in p


def test_a_later_repair_is_told_what_was_tried_and_when_it_changed_nothing():
    history = [{"round": 1, "failing": ["t::a", "t::b"], "changed": ["src/app.py"]}, {"round": 2, "failing": ["t::a", "t::b"], "changed": []}]
    p = repair_prompt(3, "pytest -q", PYTEST_OUT, ["t::a", "t::b"], {}, "", history, stalled=1)
    assert "What was tried in the earlier rounds" in p and "round 1: 2 test(s) failed (t::a, t::b); you changed src/app.py" in p and "round 2: 2 test(s) failed (t::a, t::b); you changed no file" in p
    assert "did NOT change the result" in p and "must be different" in p


def test_a_failure_is_the_same_when_the_same_tests_fail_the_same_way():
    from app.orchestrator.repair import signature
    assert signature("x", ["b", "a"]) == signature("y", ["a", "b"]) and signature("same tail", []) == signature("same tail", []) and signature("one", []) != signature("two", [])


def test_change_requests_start_where_they_touch():
    assert suggest_from_stage("fix the rounding bug") == 5
    assert suggest_from_stage("add more tests for division") == 6
    assert suggest_from_stage("move storage to a database module") == 3
    assert suggest_from_stage("add a modulo operation") == 1


def test_run_log_reads_back_and_summarises(tmp_path):
    log = RunLog(tmp_path)
    rid = log.new_run("t")
    log.append(rid, "stage_start", stage=1, agent="a", model="m")
    log.append(rid, "step", stage=1, agent="a", model="m", tool="create_file", args="docs/x.md", ok=True, result="Created", ms=12)
    log.append(rid, "stage_end", stage=1, status="review", reason="", ms=2000, model="m")
    log.append(rid, "approved", stage=1)
    assert [e["kind"] for e in log.read(rid)] == ["run_start", "stage_start", "step", "stage_end", "approved"]
    assert [x["status"] for x in stage_timeline(log.read(rid))] == ["running", "review", "approved"]
    rep = build_report(rid, log.read(rid))
    assert rep["stages"][0]["outcome"] == "approved" and rep["stages"][0]["tool_calls"] == 1 and rep["stages"][0]["seconds"] == 2.0
    assert log.list_runs()[0]["id"] == rid and log.read("../etc") == []
    assert summarize_args({"path": "a.py", "content": "SECRET"}) == "a.py" and "SECRET" not in summarize_args({"content": "SECRET"})
    assert "| 1. Requirements | approved |" in report_markdown(rep)


# ------------------------------------------------------------------ through the API
def finish_until_verification(orch):
    for n in range(1, 7):
        run(orch, n)
        approve(orch, n)


def test_a_failing_test_is_repaired_and_the_run_log_shows_it(orch):
    orch.behaviour.update(tests_pass=False, repairs=True)
    finish_until_verification(orch)
    v = run(orch, 7)
    assert v["stages"][6]["status"] == "review", v["stages"][6]["reason"]
    assert "Verdict: PASSED" in (orch.p / "docs" / "07-test-results.md").read_text() and "== 2" in (orch.p / "tests" / "test_app.py").read_text()
    rid = v["current_run"]
    detail = orch.get(f"/api/orchestrator/{orch.pid}/runs/{rid}").json()
    kinds = [e["kind"] for e in detail["events"]]
    assert kinds.count("repair") == 1 and kinds.count("tests") == 2 and kinds[0] == "run_start"
    tests = [e for e in detail["events"] if e["kind"] == "tests"]
    assert [t["ok"] for t in tests] == [False, True] and tests[0]["failing"] == ["tests/test_app.py::test_add"]
    step = next(e for e in detail["events"] if e["kind"] == "step" and e.get("repair_round") == 1)
    assert step["tool"] == "edit_file" and step["agent"] == "debugger" and step["args"] == "tests/test_app.py" and step["ms"] >= 0
    s7 = [x for x in detail["timeline"] if x["stage"] == 7]
    assert [x["status"] for x in s7] == ["running", "review"]


def test_two_failed_repair_rounds_are_logged_and_summarised(orch):
    orch.behaviour.update(tests_pass=False, repairs=False)
    finish_until_verification(orch)
    v = run(orch, 7)
    assert v["stages"][6]["status"] == "failed"
    rid = v["current_run"]
    rep = orch.get(f"/api/orchestrator/{orch.pid}/runs/{rid}/report").json()
    s7 = next(s for s in rep["stages"] if s["n"] == 7)
    assert s7["repair_rounds"] == 2 and s7["outcome"] == "failed" and s7["failing_tests"] == ["tests/test_app.py::test_add"] and s7["test_runs"] == 3
    assert rep["totals"]["repair_rounds"] == 2 and rep["totals"]["tool_calls"] >= 5
    assert [s["n"] for s in rep["stages"]] == [1, 2, 3, 4, 5, 6, 7] and all(s["outcome"] == "approved" for s in rep["stages"][:6])
    ex = orch.post(f"/api/orchestrator/{orch.pid}/runs/{rid}/report/export").json()
    assert ex["path"] == "docs/08-run-report.md"
    md = (orch.p / "docs" / "08-run-report.md").read_text()
    assert "| 7. Verification | failed | 1 |" in md and "tests/test_app.py::test_add" in md and "Repair rounds: 2" in md
    lines = [json.loads(l) for l in (orch.p / ".zeus" / "orchestrator" / "runs" / f"{rid}.jsonl").read_text().splitlines()]
    assert all({"t", "run", "kind"} <= set(l) for l in lines)                                   # one JSON object per line, each timestamped


def test_runs_listing_and_unknown_runs(orch):
    run(orch, 1)
    runs = orch.get(f"/api/orchestrator/{orch.pid}/runs").json()
    assert len(runs["runs"]) == 1 and runs["current"] == runs["runs"][0]["id"]
    assert orch.get(f"/api/orchestrator/{orch.pid}/runs/20200101-000000-abcd").status_code == 404
    assert orch.get(f"/api/orchestrator/{orch.pid}/runs/..%2Fstate").status_code in (404, 422)


def test_a_change_request_picks_the_stage_updates_only_what_it_needs_and_retests(orch):
    finish_until_verification(orch)
    run(orch, 7); approve(orch, 7)
    before = {n: (orch.p / "docs" / f).read_text() for n, f in ((1, "01-srs.md"), (2, "02-system-spec.md"), (3, "03-hld.md"), (4, "04-lld.md"))}
    first_run = orch.get(f"/api/orchestrator/{orch.pid}").json()["current_run"]
    v = orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "fix the rounding bug in add"}).json()      # no stage given: a bug fix starts at the code
    assert [s["status"] for s in v["stages"]] == ["approved"] * 4 + ["stale"] * 3 and v["current_run"] != first_run
    changelog = (orch.p / "docs" / "CHANGELOG.md").read_text()
    assert "fix the rounding bug" in changelog and "Re-do from Implementation" in changelog
    for n in (5, 6, 7):
        v = run(orch, n)
        assert v["stages"][n - 1]["status"] == "review", v["stages"][n - 1]["reason"]
        approve(orch, n)
    after = {n: (orch.p / "docs" / f).read_text() for n, f in ((1, "01-srs.md"), (2, "02-system-spec.md"), (3, "03-hld.md"), (4, "04-lld.md"))}
    assert after == before                                                                         # nothing unrelated was touched
    assert "Implementation: updated" in (orch.p / "docs" / "CHANGELOG.md").read_text()
    rep = orch.get(f"/api/orchestrator/{orch.pid}/runs/{v['current_run']}/report").json()
    assert rep["label"].startswith("change request") and [s["n"] for s in rep["stages"]] == [5, 6, 7] and rep["stages"][2]["outcome"] == "approved"


def test_the_default_coder_is_used_when_installed_and_chosen_models_win(orch, monkeypatch):
    from app.modelconnectors.ollama.provider import OllamaProvider

    async def tags(self):
        return [{"name": "qwen3-coder:30b", "size": 1, "details": {}}, {"name": "other:7b", "size": 1, "details": {}}]
    monkeypatch.setattr(OllamaProvider, "list_models", tags)
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"models": {"planning": "other:7b"}})
    v = orch.get(f"/api/orchestrator/{orch.pid}").json()
    by = {s["key"]: s["model"] for s in v["stages"]}
    assert by["requirements"] == "other:7b" and by["implementation"] == "qwen3-coder:30b" and by["verification"] == "qwen3-coder:30b"
    assert v["default_coder"] == "qwen3-coder:30b" and v["default_coder_installed"] is True
