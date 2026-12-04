"""A change request starts its phases by itself: nobody has to press Run for each. And the design asks for the work packages that decide whether parts are built at the same time."""
import time

from app.orchestrator.stages import BY_N, LLD, build_prompt

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import approve, orch, run, settle  # noqa: F401


def finish_everything(orch):
    run(orch, 1)
    for n in range(1, 8):
        approve(orch, n) if orch.get(f"/api/orchestrator/{orch.pid}").json()["stages"][n - 1]["status"] == "review" else None
        settle(orch)
    v = orch.get(f"/api/orchestrator/{orch.pid}").json()
    assert all(s["status"] == "approved" for s in v["stages"])


def test_a_change_request_starts_the_first_phase_it_touches_without_a_run_click(orch):
    finish_everything(orch)
    r = orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "Add a subtract function", "from_stage": 5})
    assert r.status_code == 200
    for _ in range(100):                                                                   # (no call to /stages/5/run: it began by itself)
        v = orch.get(f"/api/orchestrator/{orch.pid}").json()
        if v["stages"][4]["status"] == "review":
            break
        time.sleep(0.1)
    assert v["stages"][4]["status"] == "review" and v["stages"][4]["change"] == ""                  # it ran with the change in front of it and is waiting for your approval
    assert v["stages"][5]["status"] == "stale" and v["stages"][3]["status"] == "approved"           # what comes after waits for this one; what came before is untouched
    assert "Add a subtract function" in (orch.p / "docs" / "05-coding-notes.md").read_text()


def test_with_auto_proceed_the_whole_change_runs_through(orch):
    finish_everything(orch)
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": True})
    assert orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "Make add() reject strings", "from_stage": 1}).status_code == 200
    for _ in range(300):
        v = orch.get(f"/api/orchestrator/{orch.pid}").json()
        if not v["running"] and all(s["status"] == "approved" for s in v["stages"]):
            break
        time.sleep(0.1)
    assert all(s["status"] == "approved" for s in v["stages"]) and not v["running"]                  # requirements to verification, with nobody pressing anything


def test_a_change_that_cannot_start_says_so_in_the_conversation(orch, monkeypatch):
    finish_everything(orch)
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"models": {}})
    monkeypatch.setattr("app.orchestrator.stages.DEFAULT_CODER", "none:0b")
    from app.api.routes import orchestrator as routes  # noqa: F401
    r = orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "Something", "from_stage": 5})
    assert r.status_code == 200
    thread = orch.get(f"/api/orchestrator/{orch.pid}").json()["thread"]
    assert any(m["kind"] == "change" for m in thread)                                               # the request itself is always recorded


def test_the_design_asks_for_work_packages_and_the_implementation_is_told_how_to_use_them():
    assert "Work packages" in LLD and "WP-1: everything" in LLD
    p = build_prompt(BY_N[5], "x", {})
    assert "work packages" in p and "spawn_pipeline" in p and "do not overlap" in p and "build it all yourself" in p
    assert "spawn_pipeline" not in build_prompt(BY_N[6], "x", {}) and "spawn_pipeline" not in build_prompt(BY_N[4], "x", {})


def test_a_change_request_that_only_rewrites_the_notes_is_not_accepted(orch):
    """Real failure: the engineer's fix rounds rewrote docs/05-coding-notes.md and never touched src/, so every phase 'passed' and the website stayed the same."""
    from app.orchestrator.pipeline import code_fingerprint
    finish_everything(orch)
    before = code_fingerprint(orch.p, "docs")
    (orch.p / "docs" / "05-coding-notes.md").write_text("notes only\n" * 20)                                        # documents are not the code
    assert code_fingerprint(orch.p, "docs") == before
    (orch.p / "src").mkdir(exist_ok=True)
    (orch.p / "src" / "x.py").write_text("print(1)\n")
    assert code_fingerprint(orch.p, "docs") != before
    (orch.p / "src" / "__pycache__").mkdir(exist_ok=True)
    changed = code_fingerprint(orch.p, "docs")
    (orch.p / "src" / "__pycache__" / "x.pyc").write_text("c")
    (orch.p / "instance").mkdir(exist_ok=True)
    (orch.p / "instance" / "books.db").write_text("d")
    assert code_fingerprint(orch.p, "docs") == changed                                                              # caches and databases are not the code


def test_the_change_phase_fails_with_a_clear_reason_when_the_model_only_writes_the_notes(orch):
    finish_everything(orch)
    orch.behaviour["notes_only"] = True                                                                              # the model rewrites docs/05 and leaves src/ alone
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": False})
    orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "make the header purple", "from_stage": 5})
    for _ in range(300):
        v = orch.get(f"/api/orchestrator/{orch.pid}").json()
        if not v["running"] and v["stages"][4]["status"] in ("failed", "review"):
            break
        time.sleep(0.1)
    assert v["stages"][4]["status"] == "failed" and "The change request was not applied" in v["stages"][4]["reason"] and "make the header purple" in v["stages"][4]["reason"]


def test_the_history_lists_the_steps_and_a_checkpoint_can_be_restored(orch):
    finish_everything(orch)
    h = orch.get(f"/api/orchestrator/{orch.pid}/history").json()
    assert h["steps"] and h["steps"][0]["id"] == h["mark"] and not h["running"]
    paths = [s["path"] for s in h["steps"]]
    assert "src/app.py" in paths and "docs/05-coding-notes.md" in paths
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"auto_proceed": False})
    mark = h["mark"]
    orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "Add a subtract function", "from_stage": 5})
    for _ in range(100):
        v = orch.get(f"/api/orchestrator/{orch.pid}").json()
        if not v["running"] and v["stages"][4]["status"] == "review":
            break
        time.sleep(0.1)
    assert "Add a subtract function" in (orch.p / "src" / "app.py").read_text()
    r = orch.post(f"/api/orchestrator/{orch.pid}/history/{mark}/restore")                        # back to before the change request
    assert r.status_code == 200 and "src/app.py" in r.json()["restored"]
    assert "Add a subtract function" not in (orch.p / "src" / "app.py").read_text()
    assert orch.post(f"/api/orchestrator/{orch.pid}/history/99999/restore").status_code == 404
