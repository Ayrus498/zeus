"""Stop what a pipeline is running, and retry it afterwards."""
import asyncio
import time

import pytest

from app.modelconnectors.ollama.provider import OllamaProvider

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_debug import build, debugger  # noqa: F401
from .test_orchestrator import approve, orch, run, settle  # noqa: F401


@pytest.fixture
def slow(debugger, monkeypatch):
    """A model that never answers while `hang` is on (a stage or the debugger that is working)."""
    flag = {"hang": True}
    inner = OllamaProvider.chat_stream

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if flag["hang"] and (last.startswith("STAGE") or last.startswith("DEBUG REQUEST")):
            await asyncio.sleep(120)
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)
    debugger.flag = flag
    return debugger


def view(api_):
    return api_.get(f"/api/orchestrator/{api_.pid}").json()


def wait_running(api_):
    for _ in range(100):
        if view(api_)["running"]:
            return
        time.sleep(0.05)
    raise AssertionError("it never started")


def test_a_running_stage_can_be_stopped_and_then_retried(slow):
    assert slow.post(f"/api/orchestrator/{slow.pid}/stages/1/run", json={"feedback": ""}).status_code == 200
    wait_running(slow)
    assert view(slow)["stages"][0]["status"] == "running"
    r = slow.post(f"/api/orchestrator/{slow.pid}/stop")
    assert r.status_code == 200
    v = r.json()
    s1 = v["stages"][0]
    assert v["running"] is False and s1["status"] == "failed" and s1["reason"] == "You stopped it." and s1["attempts"] == 0           # a stop is not a failure: nothing counts against it
    assert s1["blocked"] is None                                                                                                       # and it can start again at once
    slow.flag["hang"] = False                                                                                                          # retry
    v = run(slow, 1)
    assert v["stages"][0]["status"] == "review" and v["stages"][0]["reason"] == ""


def test_stopping_when_nothing_runs_and_from_a_web_page_is_refused(slow):
    r = slow.post(f"/api/orchestrator/{slow.pid}/stop")
    assert r.status_code == 409 and "Nothing is running" in r.json()["detail"]
    assert slow.post(f"/api/orchestrator/{slow.pid}/stop", headers={"origin": "https://evil.example"}).status_code == 403


def test_the_debugger_can_be_stopped_too(slow):
    slow.flag["hang"] = False
    build(slow)
    slow.flag["hang"] = True
    assert slow.post(f"/api/orchestrator/{slow.pid}/debug", json={"text": "it is slow"}).status_code == 200
    wait_running(slow)
    assert slow.post(f"/api/orchestrator/{slow.pid}/stop").status_code == 200
    e = slow.get(f"/api/orchestrator/{slow.pid}/debug").json()["entries"][0]
    assert e["status"] == "failed" and e["summary"] == "You stopped it." and view(slow)["running"] is False


def test_a_stopped_stage_does_not_start_the_next_one_by_itself(slow):
    slow.put(f"/api/orchestrator/{slow.pid}/setup", json={"auto_proceed": True})
    slow.post(f"/api/orchestrator/{slow.pid}/stages/1/run", json={"feedback": ""})
    wait_running(slow)
    slow.post(f"/api/orchestrator/{slow.pid}/stop")
    time.sleep(0.5)
    v = view(slow)
    assert v["running"] is False and [s["status"] for s in v["stages"]][:2] == ["failed", "pending"]
