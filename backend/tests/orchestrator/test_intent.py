"""One prompt box for a new request, feedback, a change request or an error to debug: a small model sorts the message, rules and /commands are the fallbacks."""
import json
import time

import pytest

from app.modelconnectors.ollama.provider import OllamaProvider
from app.orchestrator import intent as I

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_debug import debugger, build, wait_debug  # noqa: F401
from .test_orchestrator import approve, orch, run, settle  # noqa: F401


def test_a_command_is_taken_as_said():
    assert I.slash("/debug  it crashes on start") == ("debug", "it crashes on start")
    assert I.slash("/Change: also subtraction") == ("change", "also subtraction")
    assert I.slash("/feedback") == ("feedback", "")
    assert I.slash("a /debug in the middle") == (None, "a /debug in the middle") and I.slash("/unknown x")[0] is None


@pytest.mark.parametrize("text,has,statuses,want", [
    ("A small calculator with history", False, {}, "request"),
    ("Error: Cannot find module '/x/index.js'\n  at Module._resolveFilename", True, {1: "review"}, "debug"),
    ("Launch failed with this error:\n\nnothere.js was not found", True, {1: "approved"}, "debug"),
    ("make the requirements shorter", True, {1: "review", 2: "pending"}, "feedback"),
    ("also support subtraction", True, {n: "approved" for n in range(1, 8)}, "change"),
    ("hello", True, {1: "pending"}, "feedback"),
])
def test_the_rules_when_no_model_can_decide(text, has, statuses, want):
    assert I.by_rules(text, has, statuses) == want


def test_the_models_answer_is_read_carefully():
    assert I.parse('{"intent": "debug"}') == "debug" and I.parse('Sure!\n```json\n{"intent": "Change"}\n```') == "change"
    assert I.parse("feedback") == "feedback" and I.parse("it is either feedback or change") is None and I.parse('{"intent": "poem"}') is None and I.parse("") is None


def test_the_smallest_real_model_sorts_the_messages():
    models = [{"name": "big:30b", "size": 30}, {"name": "nomic-embed-text", "size": 1}, {"name": "small:1b", "size": 2}, {"name": "mid:7b", "size": 7}]
    assert I.pick_model(models) == "small:1b" and I.pick_model(models, "mid:7b") == "mid:7b" and I.pick_model(models, "gone") == "small:1b" and I.pick_model([]) is None
    assert I.pick_model([{"name": "e-embed", "size": 1}]) is None


def test_the_prompt_to_the_model_names_the_project_state():
    m = I.messages("fix it", True, {1: "approved", 2: "review"}, {1: "Requirements", 2: "System design"})
    assert m[0]["role"] == "system" and "request" in m[0]["content"] and "1. Requirements: approved; 2. System design: review" in m[1]["content"] and "fix it" in m[1]["content"]
    assert "no request yet" in I.messages("x", False, {}, {})[1]["content"]


# ------------------------------------------------------------------ the route
@pytest.fixture
def sorter(debugger, monkeypatch):
    """The model that sorts messages answers with a prepared intent (and the requests it was sent are kept)."""
    sent, answer = [], {"intent": None}
    inner = OllamaProvider.chat_stream

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        if messages and messages[0]["role"] == "system" and messages[0]["content"].startswith("You sort one message"):
            sent.append(messages)
            yield {"message": {"role": "assistant", "content": json.dumps({"intent": answer["intent"]}) if answer["intent"] else "no idea"}}
            yield {"done": True, "prompt_eval_count": 1, "eval_count": 1}
            return
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)
    debugger.sorted, debugger.answer = sent, answer
    return debugger


def say(api_, text, **kw):
    return api_.post(f"/api/orchestrator/{api_.pid}/prompt", json={"text": text, **kw})


def test_the_first_message_is_the_request_and_starts_the_first_phase(sorter):
    fresh = project(sorter, "fresh")
    sorter.put(f"/api/orchestrator/{fresh['id']}/setup", json={"models": {"coding": MODEL, "planning": MODEL}})
    sorter.put(f"/api/projects/{fresh['id']}/permissions", json={"mode": "trusted"})
    r = sorter.post(f"/api/orchestrator/{fresh['id']}/prompt", json={"text": "a calculator that adds numbers"})
    assert r.status_code == 200 and r.json()["intent"] == "request" and r.json()["pipeline"] == "main"
    for _ in range(100):
        v = sorter.get(f"/api/orchestrator/{fresh['id']}").json()
        if v["stages"][0]["status"] == "review":
            break
        time.sleep(0.1)
    assert v["request"] == "a calculator that adds numbers" and v["stages"][0]["status"] == "review" and v["thread"][0]["kind"] == "request"


def test_the_model_tells_feedback_from_a_change_and_an_error(sorter):
    run(sorter, 1)                                                                          # phase 1 waits for review
    sorter.answer["intent"] = "feedback"
    r = say(sorter, "make it shorter").json()
    assert r["intent"] == "feedback" and r["via"] == "model" and r["stage"] == 1 and sorter.sorted                # the review model got the message and the project state
    settle(sorter)
    msgs = sorter.get(f"/api/orchestrator/{sorter.pid}").json()["thread"]
    assert any(m["kind"] == "feedback" and m["text"] == "make it shorter" and m["stage"] == 1 for m in msgs)


def test_a_change_to_a_finished_project(sorter):
    build(sorter)
    sorter.answer["intent"] = "change"
    r = say(sorter, "also support subtraction").json()
    assert r["intent"] == "change" and r["via"] == "model"
    v = sorter.get(f"/api/orchestrator/{sorter.pid}").json()
    assert v["changes"][-1]["text"] == "also support subtraction" and any(m["kind"] == "change" for m in v["thread"])
    settle(sorter)


def test_a_message_the_model_cannot_sort_falls_back_to_the_rules_and_commands_skip_the_model(sorter):
    build(sorter)
    sorter.answer["intent"] = None
    r = say(sorter, "Error: add('1','2') returns '12' and the page is not working").json()
    assert r["intent"] == "debug" and r["via"] == "rules"
    wait_debug(sorter)
    n = len(sorter.sorted)
    r = say(sorter, "/debug the second concern").json()
    assert r["intent"] == "debug" and r["via"] == "command" and len(sorter.sorted) == n                 # no model call for a command
    wait_debug(sorter)
    assert sorter.get(f"/api/orchestrator/{sorter.pid}/debug").json()["entries"][0]["text"] == "the second concern"


def test_a_second_request_is_a_change_request_and_never_a_new_pipeline(sorter):
    run(sorter, 1)
    sorter.answer["intent"] = "request"
    r = say(sorter, "an export to CSV feature as its own piece of work").json()
    assert r["intent"] == "change" and "taken as a change request" in r["note"] and r["pipeline"] == "main"
    pls = sorter.get(f"/api/orchestrator/{sorter.pid}/pipelines").json()["pipelines"]
    assert [p["id"] for p in pls] == ["main"]                                                       # a pipeline is only ever started by the Orchestrator
    assert "an export to CSV feature" in " ".join(m["text"] for m in sorter.get(f"/api/orchestrator/{sorter.pid}").json()["thread"] if m["kind"] == "change")


def test_the_page_can_say_what_it_is_and_empty_commands_and_remote_callers_are_refused(sorter):
    build(sorter)
    r = say(sorter, "Launch failed with this error:\n\nnothere.js was not found", intent="debug").json()
    assert r["intent"] == "debug" and r["via"] == "page"
    wait_debug(sorter)
    assert say(sorter, "/change").status_code == 400
    assert sorter.post(f"/api/orchestrator/{sorter.pid}/prompt", json={"text": "x"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert say(sorter, "x", intent="poem").status_code == 422
