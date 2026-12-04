"""The sandbox in the pipeline: when it cannot start, the stage stops and says how to fix it (no silent fallback); the owner's switch turns it off; what a sandboxed run did is in the run log."""
import pytest

from app.orchestrator.runlog import RunLog
from app.orchestrator.state import Store
from app.toolchain import sandbox as sbx

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import approve, orch, run, settle  # noqa: F401


def to_stage_6(orch):
    """Stages 1 to 6 are done and approved except the last, whose approval starts verification (approving a stage starts the next one)."""
    for n in range(1, 7):
        v = run(orch, n)
        assert v["stages"][n - 1]["status"] == "review", (n, v["stages"][n - 1])
        if n < 6:
            approve(orch, n)


def verify(orch):
    approve(orch, 6)
    return settle(orch)


def test_a_stage_stops_with_the_install_instructions_when_the_sandbox_cannot_start(orch, monkeypatch):
    to_stage_6(orch)
    msg = "The sandbox cannot start: bubblewrap (bwrap) is not installed. " + sbx.INSTALL_HINT
    monkeypatch.setattr(sbx.Sandbox, "ready", lambda self: (False, msg))
    v = verify(orch)
    s = v["stages"][6]
    assert s["status"] == "failed" and s["reason"].startswith("The sandbox cannot start") and "sudo apt install bubblewrap" in s["reason"] and "ZEUS_SANDBOX=off" in s["reason"]
    assert "07-test-results" not in (s["reason"] or "") and not (orch.p / "docs" / "07-test-results.md").exists()      # the tests were not run: no fallback, no result document
    assert not orch.app.state.db.q("SELECT id FROM executions WHERE command LIKE '%pytest%'")                         # nothing was executed


def test_with_the_sandbox_switched_off_by_the_owner_the_tests_run_the_old_way(orch, monkeypatch):
    to_stage_6(orch)
    monkeypatch.setattr(sbx.Sandbox, "ready", lambda self: (False, "The sandbox cannot start: test"))
    assert orch.put("/api/settings", json={"sandbox": "off"}).status_code == 200
    v = verify(orch)
    assert v["stages"][6]["status"] == "review"                                                     # only the owner's setting does this
    store = Store(str(orch.p))
    events = RunLog(store.dir).read(store.load()["current_run"])
    assert not [e for e in events if e["kind"] == "sandbox"]                                         # and the log says nothing ran in a sandbox
    orch.put("/api/settings", json={"sandbox": "bwrap"})


@pytest.mark.skipif(not sbx.Sandbox(".").ready()[0], reason="bubblewrap cannot run here")
def test_the_run_log_says_which_sandbox_and_network_the_tests_ran_in(orch):
    to_stage_6(orch)
    v = verify(orch)
    assert v["stages"][6]["status"] == "review"
    store = Store(str(orch.p))
    events = RunLog(store.dir).read(store.load()["current_run"])
    boxes = [e for e in events if e["kind"] == "sandbox"]
    assert boxes and boxes[0]["backend"] == "bwrap" and boxes[0]["network"] == "off" and "pytest" in boxes[0]["command"]


def test_the_pipeline_view_tells_the_owner_about_the_sandbox(orch, monkeypatch):
    monkeypatch.delenv("ZEUS_SANDBOX", raising=False)
    v = orch.get(f"/api/orchestrator/{orch.pid}").json()["sandbox"]
    assert v["mode"] == "bwrap" and isinstance(v["ready"], bool)
    msg = "The sandbox cannot start: bubblewrap (bwrap) is not installed. " + sbx.INSTALL_HINT
    monkeypatch.setattr(sbx.Sandbox, "ready", lambda self: (False, msg))
    v = orch.get(f"/api/orchestrator/{orch.pid}").json()["sandbox"]
    assert v == {"mode": "bwrap", "ready": False, "why": msg} and "sudo apt install bubblewrap" in v["why"]           # the page can say how to fix it
    assert orch.put("/api/settings", json={"sandbox": "off"}).status_code == 200
    v = orch.get(f"/api/orchestrator/{orch.pid}").json()["sandbox"]
    assert v["mode"] == "off" and "switched off" in v["why"]
    orch.put("/api/settings", json={"sandbox": "bwrap"})
