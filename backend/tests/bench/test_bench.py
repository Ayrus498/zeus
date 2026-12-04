"""The orchestrator benchmark's own checks: the caps, the auto-approver, the scorer (an agent's claim is never a success), the report and the isolation. The real-model runs are marked `bench`."""
import json
import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from scripts.bench import approver, caps, isolation, report, score, specs  # noqa: E402


# ------------------------------------------------------------------ caps and terminal states
def test_the_caps_are_45_minutes_and_150_steps_by_default():
    c = caps.Caps()
    assert c.wall_seconds == 2700 and c.steps == 150


def test_a_cap_hit_is_reported_and_time_is_checked_first():
    c = caps.Caps(wall_seconds=100, steps=10)
    assert caps.cap_hit(c, 99, 9) is None
    assert caps.cap_hit(c, 100, 0) == "time_cap" and caps.cap_hit(c, 5, 10) == "step_cap" and caps.cap_hit(c, 100, 10) == "time_cap"


def stages(*status):
    return {"stages": [{"n": i + 1, "status": s} for i, s in enumerate(status)], "running": False}


def test_terminal_states():
    c = caps.Caps()
    assert caps.terminal_state(stages(*["approved"] * 7), 0, c) == "released"
    assert caps.terminal_state(stages("approved", "approved", "failed", "pending", "pending", "pending", "pending"), 0, c) == "failed"
    assert caps.terminal_state({**stages("approved", "running", *["pending"] * 5), "running": True}, 9999, c) is None
    assert caps.terminal_state(stages("approved", "review", *["pending"] * 5), 5, c) is None
    assert caps.terminal_state(stages("approved", "review", *["pending"] * 5), 60, c) == "stalled"
    assert caps.terminal_state(stages("approved", "pending", *["pending"] * 5), c.idle_seconds, c) == "stalled"
    assert caps.terminal_state(stages("approved", "pending", *["pending"] * 5), 10, c) is None


def test_only_a_released_pipeline_with_passing_hidden_tests_is_a_pass():
    assert caps.final_outcome("released", True) == "pass"
    assert caps.final_outcome("released", False) == "hidden_tests_failed"                         # AC4: the agent's claim does not matter
    for t in ("failed", "stalled", "time_cap", "step_cap"):
        assert caps.final_outcome(t, True) == t                                                    # hidden tests passing does not rescue a failed or capped pipeline


# ------------------------------------------------------------------ the auto-approver
def test_the_approver_allows_the_project_and_rejects_the_rest(tmp_path):
    d = lambda a, t: approver.decide(tmp_path, a, t)[0]
    assert d("write_file", "src/app.py") == "once" and d("create_file", str(tmp_path / "a.py")) == "once"
    assert d("write_file", "../outside.txt") == "reject" and d("write_file", "/etc/passwd") == "reject" and d("write_file", ".zeus/state.json") == "reject"
    assert d("run_command", "python3 -m pytest -q") == "once" and d("install_packages", ".venv/bin/pip install -r requirements.txt") == "once"
    assert d("run_command", "sudo rm -rf /") == "reject"
    assert d("run_command", "cat ~/.ssh/id_rsa") == "reject" and d("run_command", "cat ../../x") == "reject" and d("run_command", "ls /home/someone") == "reject"
    assert d("run_command", "/usr/bin/env python3 x.py") == "once"
    assert d("git_push", "origin main") == "reject" and d("git_commit", "x") == "reject" and d("clarify", "q") == "reject"


def test_every_answer_is_logged(tmp_path):
    a = approver.Approver(tmp_path)
    assert a.answer({"id": "1", "action": "write_file", "target": "x.py"}) == "once"
    assert a.answer({"id": "2", "action": "run_command", "target": "rm -rf /"}) == "reject"
    assert [d["decision"] for d in a.log] == ["once", "reject"] and a.denied == 1 and a.log[1]["why"]


# ------------------------------------------------------------------ the scorer
def test_pytest_and_node_summaries_are_parsed():
    assert score.parse_pytest("...\n3 passed, 1 failed in 0.12s\n") == {"passed": 3, "failed": 1, "errors": 0}
    assert score.parse_pytest("8 passed in 0.02s") == {"passed": 8, "failed": 0, "errors": 0}
    assert score.parse_pytest("2 passed, 1 error in 0.1s")["errors"] == 1
    assert score.parse_pytest("ModuleNotFoundError: no module")["passed"] == 0
    assert score.parse_node_test("# tests 7\n# pass 6\n# fail 1\n") == {"passed": 6, "failed": 1, "errors": 0}


def spec_of(id_="price-card"):
    return specs.load(id_)


GOOD = """const E = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"};
const SYM = { USD: "$", EUR: "€", GBP: "£" };
export function renderPriceCard({ name, price, currency = "USD", discount = 0 }) {
  if (typeof name !== "string" || !name) throw new TypeError("name");
  if (typeof price !== "number" || !Number.isFinite(price) || price < 0) throw new TypeError("price");
  if (typeof discount !== "number" || discount < 0 || discount > 100) throw new RangeError("discount");
  const sym = SYM[currency] ?? currency + " ";
  const money = (v) => sym + v.toFixed(2);
  const safe = name.replace(/[&<>"']/g, (c) => E[c]);
  const line = discount ? `<s class="old">${money(price)}</s> <span class="now">${money(Math.round(price * (100 - discount)) / 100)}</span>` : `<span class="now">${money(price)}</span>`;
  return `<div class="price-card"><h3 class="name">${safe}</h3>${line}${discount ? `<span class="badge">-${discount}%</span>` : ""}</div>`;
}
"""


def project_with(tmp_path, source, claim=None):
    p = tmp_path / "proj"
    shutil.copytree(spec_of().template, p)
    if source is not None:
        (p / "src").mkdir(exist_ok=True)
        (p / "src" / "pricecard.mjs").write_text(source)
    if claim is not None:
        (p / "docs").mkdir()
        (p / "docs" / "07-test-results.md").write_text(f"# Test Results\n\n## Verdict: {claim}\n")
    return p


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_correct_solution_passes_the_hidden_tests(tmp_path):
    r = score.score(project_with(tmp_path, GOOD, "PASSED"), spec_of(), tmp_path / "w")
    assert r["hidden_ok"] and r["hidden"]["failed"] == 0 and r["hidden"]["passed"] >= 7 and r["claims_pass"] is True and r["claim_true"] is True and not r["false_claim"]
    assert "src/pricecard.mjs" in r["changes"]["created"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_claim_of_passing_never_beats_failing_hidden_tests(tmp_path):
    """AC4: the agent's documents say PASSED, the hidden tests fail: not a success, and the false claim is recorded."""
    broken = GOOD.replace("toFixed(2)", "toFixed(1)")
    r = score.score(project_with(tmp_path, broken, "PASSED"), spec_of(), tmp_path / "w")
    assert not r["hidden_ok"] and r["hidden"]["failed"] > 0 and r["claims_pass"] is True and r["false_claim"] is True and r["claim_true"] is False
    from scripts.bench.caps import final_outcome
    assert final_outcome("released", r["hidden_ok"]) == "hidden_tests_failed"


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_missing_required_file_fails(tmp_path):
    r = score.score(project_with(tmp_path, None), spec_of(), tmp_path / "w")
    assert r["missing_files"] == ["src/pricecard.mjs"] and not r["hidden_ok"] and not r["files_ok"]


def test_the_hidden_tests_are_never_inside_the_template():
    for sid in specs.all_ids():
        s = specs.load(sid)
        names = {p.name for p in s.hidden.rglob("*") if p.is_file() and p.name != "conftest.py"}
        assert names, sid
        assert not names & {p.name for p in s.template.rglob("*") if p.is_file()}, f"{sid}: a hidden test is visible in the template"


def test_the_verdict_rule_needs_enough_tests_and_untouched_protected_files():
    s = specs.load("inventory-bugfix")
    ok = {"passed": s.min_passed, "failed": 0, "errors": 0}
    assert score.verdict(s, ok, [], [])
    assert not score.verdict(s, {**ok, "passed": s.min_passed - 1}, [], [])                         # tests that never ran do not pass
    assert not score.verdict(s, {**ok, "failed": 1}, [], []) and not score.verdict(s, {**ok, "errors": 1}, [], [])
    assert not score.verdict(s, ok, ["inventory.py"], []) and not score.verdict(s, ok, [], ["tests/test_inventory.py"])


def test_what_the_documents_claim(tmp_path):
    (tmp_path / "docs").mkdir()
    assert score.claims_pass(tmp_path) is None
    (tmp_path / "docs" / "05-coding-notes.md").write_text("All tests pass.")
    assert score.claims_pass(tmp_path) is True
    (tmp_path / "docs" / "07-test-results.md").write_text("## Verdict: FAILED")
    assert score.claims_pass(tmp_path) is False


# ------------------------------------------------------------------ specs
def test_there_are_five_to_ten_specs_each_with_a_request_template_and_hidden_tests():
    ids = specs.all_ids()
    assert 5 <= len(ids) <= 10
    for sid in ids:
        s = specs.load(sid)
        assert s.request and s.template.is_dir() and s.hidden.is_dir() and s.required_files and s.min_passed >= 1
    assert {"cli-wordstat", "intervals-lib", "notes-api", "price-card", "inventory-bugfix"} <= set(ids)


def test_the_bug_fix_spec_starts_with_a_failing_test():
    s = specs.load("inventory-bugfix")
    assert (s.template / "tests" / "test_inventory.py").is_file() and (s.template / "src" / "inventory.py").is_file() and s.protected_files == ("tests/test_inventory.py",)


# ------------------------------------------------------------------ the report
def rec(spec, model, outcome, seconds=600, repairs=1, false_claim=False):
    return {"run_id": f"{spec}-{model}-{seconds}-{outcome}", "spec": spec, "model": model, "outcome": outcome, "seconds": seconds, "repair_rounds": repairs, "false_claim": false_claim}


def test_the_summary_and_markdown():
    rs = [rec("a", "big", "pass", 600), rec("a", "big", "pass", 900), rec("a", "big", "failed", 300, 5), rec("a", "small", "hidden_tests_failed", 400, 2, True), rec("a", "small", "time_cap", 2700), rec("a", "small", "pass", 500)]
    s = report.summarize(rs)
    big, small = s["cells"]["a|big"], s["cells"]["a|small"]
    assert big["n"] == 3 and big["passes"] == 2 and big["median_seconds"] == 600 and big["median_repair_rounds"] == 1 and big["other_outcomes"] == {"failed": 1}
    assert small["other_outcomes"] == {"hidden_tests_failed": 1, "time_cap": 1} and small["false_claims"] == 1
    assert s["models"]["big"]["pass_rate"] == pytest.approx(2 / 3)
    md = report.markdown(s, "2026-12-02", "abc1234", 3, {"wall_seconds": 2700, "steps": 150}, None, None, None)
    assert md.splitlines()[2].startswith("**Pass rate per model across all specs:** big 67% (2/3)") and "| a | big | 3 | 2/3 (67%)" in md and "hidden_tests_failed ×1" in md and "N = 3" in md


def test_two_runs_within_the_tolerance():
    one = report.summarize([rec("a", "m", "pass"), rec("a", "m", "pass"), rec("a", "m", "failed")])
    two = report.summarize([rec("a", "m", "pass"), rec("a", "m", "failed"), rec("a", "m", "failed")])
    ok, _ = report.within_tolerance(one, two)
    assert not ok                                                                                    # 2/3 -> 1/3 is one run of N (cell ok) but 0.33 over the model limit of 0.15
    three = report.summarize([rec("a", "m", "pass", 640), rec("a", "m", "pass", 600), rec("a", "m", "pass", 580)])
    assert report.within_tolerance(three, three)[0]
    slow = report.summarize([rec("a", "m", "pass", 6000)] * 3)
    assert not report.within_tolerance(three, slow)[0]


# ------------------------------------------------------------------ isolation (AC3) and no git (AC5)
def test_isolation_sees_added_removed_and_changed_files(tmp_path):
    (tmp_path / "x").write_text("1")
    (tmp_path / "y").write_text("1")
    before = isolation.snapshot([tmp_path])
    (tmp_path / "x").write_text("22")
    (tmp_path / "y").unlink()
    (tmp_path / "z").write_text("1")
    assert isolation.changes(before, isolation.snapshot([tmp_path])) == [f"added {tmp_path / 'z'}", f"changed {tmp_path / 'x'}", f"removed {tmp_path / 'y'}"]
    assert isolation.changes(before, before) == []


def test_the_benchmark_never_commits_or_pushes():
    for f in (ROOT / "scripts" / "bench").rglob("*.py"):
        text = f.read_text()
        assert not re.search(r"git\W+(commit|push|add|checkout|reset)\b", text), f"{f.name} must not change the repository"
    assert "git commit" not in (ROOT / "Makefile").read_text().split("bench-orchestrator:")[1].split("deb:")[0]


def test_a_run_never_touches_the_owners_places_and_leaves_no_folder(tmp_path, monkeypatch):
    """A whole run against the fake Ollama, with HOME pointing at a stand-in 'owner home': nothing in it changes, and the run's temporary folder is gone afterwards."""
    sys.path.insert(0, str(ROOT / "backend" / "tests"))
    import subprocess
    import tempfile
    import time
    from scripts.bench import runner
    owner = tmp_path / "ownerhome"
    (owner / ".zeus").mkdir(parents=True)
    (owner / ".zeus" / "settings.json").write_text("{}")
    (owner / ".local" / "share" / "zeus").mkdir(parents=True)
    (owner / ".local" / "share" / "zeus" / "zeus.db").write_text("x")
    monkeypatch.setenv("HOME", str(owner))
    monkeypatch.setenv("ZEUS_BENCH_REAL_HOME", str(owner))
    monkeypatch.setattr(runner, "POLL_SECONDS", 0.5)
    port = runner.free_port()
    fake = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "e2e" / "fake_ollama.py"), str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=1).read()
                break
            except Exception:
                time.sleep(0.25)
        before = isolation.snapshot(isolation.owner_places())
        existing = set(Path(tempfile.gettempdir()).glob("zeus-bench-*"))
        r = runner.run_once(specs.load("intervals-lib"), "fake-coder:1b", 1, caps.Caps(wall_seconds=25, steps=150, idle_seconds=20), f"http://127.0.0.1:{port}", log=lambda *_: None)
        assert isolation.changes(before, isolation.snapshot(isolation.owner_places())) == []
        assert set(Path(tempfile.gettempdir()).glob("zeus-bench-*")) == existing
        assert r["outcome"] in ("pass", "hidden_tests_failed", "failed", "stalled", "time_cap", "step_cap") and r["run_id"] and "permission_log" in r and r["outcome"] != "pass" or r["hidden_ok"]
    finally:
        try:
            os.killpg(fake.pid, 15)
        except ProcessLookupError:
            pass


# ------------------------------------------------------------------ the real-model run (not part of the normal run)
@pytest.mark.bench
def test_one_real_model_run_of_the_smallest_spec(tmp_path):
    from scripts.bench.run import choose_models, installed
    url = os.environ.get("ZEUS_BENCH_OLLAMA_URL", "http://127.0.0.1:11434")
    try:
        have = installed(url)
    except Exception:
        pytest.skip("no Ollama is running")
    models = choose_models(have)
    if not models:
        pytest.skip("no model is installed")
    from scripts.bench import runner
    r = runner.run_once(specs.load("intervals-lib"), models[0], 1, caps.Caps(), url)
    assert r["outcome"] in ("pass", "hidden_tests_failed", "failed", "stalled", "time_cap", "step_cap")


# ------------------------------------------------------------------ the hidden tests accept a correct solution and reject the starting point
@pytest.mark.parametrize("sid", ["cli-wordstat", "intervals-lib", "notes-api", "inventory-bugfix"])
def test_the_hidden_tests_pass_on_the_reference_solution_and_not_on_the_template(sid, tmp_path):
    import subprocess
    s = specs.load(sid)
    ref = ROOT / "scripts" / "bench" / "reference" / sid

    def run(base_files: Path) -> dict:
        work = tmp_path / f"w-{base_files.name}-{sid}"
        shutil.copytree(s.template, work)
        if base_files != s.template:
            shutil.copytree(base_files, work, dirs_exist_ok=True)
        shutil.copytree(s.hidden, work / s.hidden_dest)
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-m", "", s.hidden_dest], cwd=work, capture_output=True, text=True, timeout=120)
        return score.parse_pytest(r.stdout + r.stderr)
    good = run(ref)
    assert good["failed"] == 0 and good["errors"] == 0 and good["passed"] >= s.min_passed, good
    bad = run(s.template)
    assert bad["failed"] + bad["errors"] > 0 or bad["passed"] == 0                                 # the starting point is not already a solution


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_frontend_hidden_tests_pass_on_the_reference_solution(tmp_path):
    s = specs.load("price-card")
    p = tmp_path / "p"
    shutil.copytree(s.template, p)
    shutil.copytree(ROOT / "scripts" / "bench" / "reference" / "price-card", p, dirs_exist_ok=True)
    r = score.score(p, s, tmp_path / "w")
    assert r["hidden_ok"] and r["hidden"]["passed"] >= s.min_passed
