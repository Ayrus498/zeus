"""The Orchestrator's agents use todo, clarify, execute_code and delegate_task (stages.py, the clarify card through the pending list, the subagents' limits)."""
import json
import re
import time

import pytest

from app.modelconnectors.ollama.provider import OllamaProvider
from app.orchestrator.stages import BY_N, CODE_TOOLS, DEPLOY, DOC_TOOLS, PLAN_TOOLS, STAGES, build_prompt

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import DOC, approve, orch, run, settle  # noqa: F401


def test_each_stage_gets_the_orchestration_tools_that_fit_it():
    for n in (1, 2, 3, 4):
        assert {"todo", "clarify"} <= set(BY_N[n].tools) and not {"execute_code", "delegate_task", "run_command"} & set(BY_N[n].tools)           # design stages may ask, never run
    for n in (5, 6):
        assert {"todo", "execute_code", "delegate_task", "run_command"} <= set(BY_N[n].tools) and "clarify" not in BY_N[n].tools                    # building stages do not stop to ask
    assert "clarify" not in DEPLOY.tools and "delegate_task" not in DEPLOY.tools
    assert set(PLAN_TOOLS) == set(DOC_TOOLS) | {"clarify"} and {"execute_code", "delegate_task"} <= set(CODE_TOOLS)


def test_the_prompt_tells_a_stage_how_to_use_only_the_tools_it_has():
    p1, p5 = build_prompt(BY_N[1], "a todo app", {}), build_prompt(BY_N[5], "a todo app", {})
    assert "`clarify`" in p1 and "BEFORE writing" in p1 and "delegate_task" not in p1 and "`todo`" not in p1
    assert "delegate_task" in p5 and "`todo`" in p5 and "execute_code" in p5 and "clarify" not in p5
    assert "clarify" not in build_prompt(BY_N[6], "x", {}) and "do not delegate" in build_prompt(BY_N[6], "x", {}).lower().replace("work that", "work that")


@pytest.fixture
def asking(orch, monkeypatch):
    """Stage 1's model asks a question first; what it was answered is kept."""
    got = {"asked": 0, "tool_text": ""}
    inner = OllamaProvider.chat_stream

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last.startswith("STAGE 1 of 7") and messages[-1]["role"] != "tool" and not got["asked"]:
            got["asked"] = 1
            yield {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "clarify", "arguments": {"questions": [
                {"question": "Which platform?", "choices": ["web", "desktop", "cli"]}, {"question": "Who uses it?"}]}}}]}}
            yield {"done": True, "prompt_eval_count": 1, "eval_count": 1}
            return
        if messages[-1]["role"] == "tool" and messages[-1].get("tool_name") == "clarify":
            got["tool_text"] = messages[-1]["content"]
            doc = re.search(r"Write the document at (docs/[\w./-]+?\.md)", last).group(1)                 # having heard the answers, the stage writes its document
            yield {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "create_file", "arguments": {"path": doc, "content": DOC, "reason": "stage"}}}]}}
            yield {"done": True, "prompt_eval_count": 1, "eval_count": 1}
            return
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)
    orch.got = got
    return orch


def wait_for_question(api_):
    for _ in range(200):
        mine = api_.get("/api/orchestrator/pending").json()["projects"].get(str(api_.pid))
        if mine and mine["permissions"]:
            v = api_.get(f"/api/orchestrator/{api_.pid}").json()
            with api_.websocket_connect(f"/ws/sessions/{v['session_id']}") as ws:
                q = next(p for p in ws.receive_json()["pending"] if p["action"] == "clarify")
            return v, q
        time.sleep(0.05)
    raise AssertionError("the stage never asked")


def answer(api_, sid, qid, decision):
    with api_.websocket_connect(f"/ws/sessions/{sid}") as ws:
        state = ws.receive_json()
        assert state["type"] == "state" and any(p["id"] == qid and p["detail"]["questions"][0]["choices"] == ["web", "desktop", "cli"] for p in state["pending"])
        ws.send_json({"type": "permission_response", "id": qid, "decision": decision})
        for _ in range(100):
            if ws.receive_json()["type"] == "run_end":
                return


def test_a_design_stage_asks_the_user_and_continues_with_the_answers(asking):
    asking.post(f"/api/orchestrator/{asking.pid}/setup", json={"request": "a small todo app"})
    assert asking.post(f"/api/orchestrator/{asking.pid}/stages/1/run", json={"feedback": ""}).status_code == 200
    v, q = wait_for_question(asking)
    assert v["stages"][0]["status"] == "running" and q["target"] == "Which platform?"                  # the pipeline shows a question is waiting (the yellow marker counts it)
    answer(asking, v["session_id"], q["id"], json.dumps(["desktop", "my family"]))
    settle(asking)
    assert "Q: Which platform?\nA: desktop" in asking.got["tool_text"] and "A: my family" in asking.got["tool_text"]
    assert asking.get(f"/api/orchestrator/{asking.pid}").json()["stages"][0]["status"] == "review"      # the stage then wrote its document


def test_skipping_the_question_lets_the_stage_use_its_judgment(asking):
    asking.post(f"/api/orchestrator/{asking.pid}/setup", json={"request": "a small todo app"})
    asking.post(f"/api/orchestrator/{asking.pid}/stages/1/run", json={"feedback": ""})
    v, q = wait_for_question(asking)
    answer(asking, v["session_id"], q["id"], "reject")
    settle(asking)
    assert "best judgment" in asking.got["tool_text"] and asking.get(f"/api/orchestrator/{asking.pid}").json()["stages"][0]["status"] == "review"




def test_the_design_and_build_stages_ask_for_one_application_that_serves_its_pages():
    for n in (3, 4, 5):
        goal = BY_N[n].goal
        assert "ONE application" in goal and "serves its own pages" in goal and "PORT" in goal and "`/api`" in goal, n
    assert "Ask nothing" not in BY_N[1].goal                                                                # (stage 1 may ask once with clarify)
