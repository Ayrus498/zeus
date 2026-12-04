"""todo, clarify, execute_code and delegate_task (toolchain/orchestration.py, the tools in toolchain/engine.py, the subagent loop in agents/engine.py)."""
import asyncio
import json

import pytest

from app.modelconnectors.ollama.provider import OllamaProvider
from app.toolchain import orchestration as orch
from app.toolchain.engine import ollama_tools

from ..api.scripted_ollama import MODEL, api, project, run_prompt  # noqa: F401


# ------------------------------------------------------------------ todo
def test_the_plan_is_replaced_merged_and_nested():
    a = orch.clean_todos([{"id": "1", "content": "design", "status": "completed"}, {"id": "2", "content": "build", "status": "in_progress"}], [], False)
    assert [t["status"] for t in a] == ["completed", "in_progress"]
    b = orch.clean_todos([{"id": "2", "status": "completed"}, {"id": "3", "content": "test", "parent": "2"}], a, True)
    assert [(t["id"], t["status"]) for t in b] == [("1", "completed"), ("2", "completed"), ("3", "pending")] and b[2]["parent"] == "2"
    assert "  [ ] 3. test" in orch.todo_text(b) and orch.todo_text(b).endswith("(2/3 done)")
    assert orch.clean_todos([{"id": "9", "content": "x"}], b, False)[0]["id"] == "9"                       # merge=false replaces


@pytest.mark.parametrize("bad,why", [([{"id": "1", "content": "", "status": "pending"}], "no content"), ([{"id": "1", "content": "x", "status": "doing"}], "status must be one of"),
                                     ([{"id": "1", "content": "a", "status": "in_progress"}, {"id": "2", "content": "b", "status": "in_progress"}], "only one"), ("nope", "list"),
                                     ([{"id": str(i), "content": "x"} for i in range(41)], "at most")])
def test_a_bad_plan_is_refused_with_a_reason(bad, why):
    with pytest.raises(ValueError, match=why):
        orch.clean_todos(bad, [], False)


async def test_todo_tool_keeps_the_plan_per_session_and_announces_it(harness, ws_dir):
    h = harness("trusted")
    h.ctx.session_id = 7
    assert (await h.call("todo"))["output"] == "The task list is empty."
    r = await h.call("todo", todos=[{"id": "1", "content": "write", "status": "in_progress"}])
    assert r["ok"] and "[>] 1. write" in r["output"] and h.events[-1] == {"type": "todo_updated", "todos": [{"id": "1", "content": "write", "status": "in_progress"}]}
    assert "[>] 1. write" in (await h.call("todo"))["output"]
    h.ctx.session_id = 8
    assert (await h.call("todo"))["output"] == "The task list is empty."                                     # another conversation has its own
    bad = await h.call("todo", todos=[{"id": "1", "content": "x", "status": "weird"}])
    assert not bad["ok"] and "was not changed" in bad["output"]


# ------------------------------------------------------------------ clarify
def test_questions_are_cleaned_and_limited():
    qs = orch.clean_questions([{"question": " Which database? ", "choices": ["sqlite", "postgres", "mysql", "mongo", "redis"], "multi_select": True}, "Who uses it?"])
    assert qs[0] == {"question": "Which database?", "choices": ["sqlite", "postgres", "mysql", "mongo"], "multi_select": True} and qs[1] == {"question": "Who uses it?", "choices": [], "multi_select": False}
    assert orch.clean_questions([{"question": "q", "choices": "a; b"}])[0]["choices"] == ["a", "b"]
    assert len(orch.clean_questions([{"question": str(i)} for i in range(9)])) == 5
    for bad in ([], "x", [{"question": " "}]):
        with pytest.raises(ValueError):
            orch.clean_questions(bad)


def test_answers_come_back_in_order_and_empty_ones_are_skipped():
    qs = orch.clean_questions(["a?", "b?"])
    assert orch.parse_answers(qs, json.dumps(["yes", ""])) == ("submitted", [{"question": "a?", "status": "answered", "user_response": "yes"}, {"question": "b?", "status": "skipped", "user_response": ""}])
    assert orch.parse_answers(qs, "reject")[0] == "cancelled"
    assert orch.parse_answers(qs, "plain text")[1][0]["user_response"] == "plain text"
    assert "A: yes" in orch.answers_text(qs, *orch.parse_answers(qs, json.dumps(["yes", "no"])))
    assert "best judgment" in orch.answers_text(qs, "cancelled", []) and "did not respond" in orch.answers_text(qs, "timed_out", [])


async def test_clarify_asks_the_user_and_returns_the_answers(harness, ws_dir):
    h = harness("trusted")
    asked = []

    async def ask(qs):
        asked.append(qs)
        return orch.parse_answers(qs, json.dumps(["sqlite"]))
    h.ctx.ask = ask
    r = await h.call("clarify", questions=[{"question": "Which database?", "choices": ["sqlite", "postgres"]}])
    assert r["ok"] and "A: sqlite" in r["output"] and asked[0][0]["choices"] == ["sqlite", "postgres"] and h.events[-1]["type"] == "clarified"
    assert "Invalid questions" in (await h.call("clarify", questions=[]))["output"]
    h.ctx.ask = None
    assert "could not be shown" in (await h.call("clarify", questions=["q?"]))["output"]                   # nobody to ask: the agent continues
    h.ctx.depth = 1
    assert not (await h.call("clarify", questions=["q?"]))["ok"]                                          # a subagent cannot ask the user


# ------------------------------------------------------------------ execute_code
SCRIPT = """
names = [f for f in list_files('.').split() ]
r = create_file('out.txt', 'made by a script')
print('created', r.ok)
print(read_file('out.txt'))
r2 = run_command('echo from-shell')
print(r2.ok, r2.strip().splitlines()[-1])
"""


async def test_a_script_calls_tools_and_only_what_it_prints_comes_back(harness, ws_dir):
    h = harness("trusted")
    r = await h.call("execute_code", code=SCRIPT)
    assert r["ok"] and "created True" in r["output"] and "made by a script" in r["output"] and "from-shell" in r["output"], r
    assert (ws_dir / "out.txt").read_text() == "made by a script"
    names = [e["name"] for e in h.events if e["type"] == "tool_call"]
    assert names == ["list_files", "create_file", "read_file", "run_command"] and all(e["from_script"] for e in h.events if e["type"] == "tool_call")


async def test_the_script_itself_needs_approval_and_so_does_each_write(harness, ws_dir):
    h = harness("approval", ["reject"])
    r = await h.call("execute_code", code="print(1)")
    assert not r["ok"] and "NOT run" in r["output"] and h.requests[0]["action"] == "run_command" and "print(1)" in h.requests[0]["detail"]["content"]


async def test_each_write_a_script_makes_asks_too(harness, ws_dir):
    h = harness("approval", ["once", "reject"])                                                           # the script is approved, its file write is not
    r = await h.call("execute_code", code="r = create_file('x.txt', 'hi')\nprint(r.ok, r)")
    assert "False" in r["output"] and "Permission denied" in r["output"] and not (ws_dir / "x.txt").exists()
    assert [q["action"] for q in h.requests] == ["run_command", "create_file"]


async def test_a_script_cannot_call_what_the_agent_may_not(harness, ws_dir):
    h = harness("trusted")
    h.ctx.allowed = {"read_file", "list_files"}
    r = await h.call("execute_code", code="print(create_file('x.txt', 'y'))\nprint(read_file('../../etc/passwd'))")
    assert "not available to scripts" in r["output"] and "Blocked" in r["output"] and not (ws_dir / "x.txt").exists()      # a path outside the folder is refused like any call


async def test_limits_failures_and_timeouts(harness, ws_dir):
    h = harness("trusted")
    r = await h.call("execute_code", code="print('x' * 80000)")
    assert r["ok"] and len(r["output"]) < orch.CODE_OUTPUT_CHARS + 100 and "output cut" in r["output"]
    r = await h.call("execute_code", code="raise SystemExit(3)")
    assert not r["ok"] and "exit code 3" in r["output"]
    r = await h.call("execute_code", code="x = 1 +")
    assert not r["ok"] and "SyntaxError" in r["output"]
    r = await h.call("execute_code", code="import time\ntime.sleep(30)", timeout=5)
    assert not r["ok"] and "stopped" in r["output"]
    r = await h.call("execute_code", code="for i in range(60):\n    last = list_files('.')\nprint(last)")
    assert "Too many tool calls" in r["output"]
    h.ctx.depth = 1
    assert not (await h.call("execute_code", code="print(1)"))["ok"]


async def test_a_script_does_not_inherit_the_apps_secrets(harness, ws_dir, monkeypatch):
    monkeypatch.setenv("OLLAMA_API_KEY", "secret-123")
    r = await harness("trusted").call("execute_code", code="import os\nprint(os.environ.get('OLLAMA_API_KEY'), os.environ.get('PATH') is not None)")
    assert r["output"].strip() == "None True"


def test_the_new_tools_are_offered_to_the_model():
    names = {t["function"]["name"] for t in ollama_tools()}
    assert {"todo", "clarify", "execute_code", "delegate_task", "skill_patch"} <= names


# ------------------------------------------------------------------ delegate_task (a real run through the engine)
@pytest.fixture
def scripted(api, monkeypatch):
    """The model's behaviour per conversation: the parent calls delegate_task, each subagent works on its goal (one file) and reports."""
    seen = []

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        seen.append(messages)
        first = next((m["content"] for m in messages if m["role"] == "user"), "")
        last_is_tool = messages[-1]["role"] == "tool"
        system = messages[0]["content"]
        if "You are a subagent" in system:
            if not last_is_tool:
                name = "a.txt" if "file a" in first else "b.txt"
                if "ASK" in first:
                    calls = [{"function": {"name": "clarify", "arguments": {"questions": ["which?"]}}}]
                elif "WRITE" in first:
                    calls = [{"function": {"name": "create_file", "arguments": {"path": name, "content": "from " + name, "reason": "subtask"}}}]
                else:
                    calls = [{"function": {"name": "list_files", "arguments": {}}}]
                yield {"message": {"role": "assistant", "content": "", "tool_calls": calls}}
            else:
                yield {"message": {"role": "assistant", "content": f"Report: finished ({messages[-1]['content'][:60]})"}}
        elif "SPLIT" in first and not last_is_tool:
            tasks = [{"goal": "WRITE file a", "role": "write", "context": "ctx a"}, {"goal": "WRITE file b", "role": "write"}]
            if "ASKING" in first:
                tasks = [{"goal": "ASK something", "role": "explore"}]
            if "ESCAPE" in first:
                tasks = [{"goal": "WRITE file a", "role": "full"}]
            yield {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "delegate_task", "arguments": {"tasks": tasks}}}]}}
        else:
            yield {"message": {"role": "assistant", "content": "All done"}}
        yield {"done": True, "prompt_eval_count": 10, "eval_count": 5, "eval_duration": 50_000_000}
    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)
    api.sent = seen
    return api


def setup_chat(api, name, mode="trusted"):
    p = project(api, name)
    api.put(f"/api/projects/{p['id']}/permissions", json={"mode": mode})
    return p, api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()


def test_subagents_work_in_parallel_in_their_own_conversations_and_only_reports_return(scripted):
    p, s = setup_chat(scripted, "deleg")
    before = len(scripted.get("/api/sessions", params={"project_id": p["id"]}).json())
    evs = run_prompt(scripted, s["id"], "SPLIT the work")
    assert (scripted.tmp / "deleg" / "a.txt").read_text() == "from a.txt" and (scripted.tmp / "deleg" / "b.txt").read_text() == "from b.txt"
    starts = [e for e in evs if e["type"] == "subagent" and e["status"] == "started"]
    ends = [e for e in evs if e["type"] == "subagent" and e["status"] == "completed"]
    assert sorted(e["index"] for e in starts) == [1, 2] and len(ends) == 2 and starts[0]["role"] == "write"
    result = next(e for e in evs if e["type"] == "tool_result" and e["name"] == "delegate_task")
    assert result["ok"] and "### Subagent 1 (write) - completed" in result["output"] and "Report: finished" in result["output"] and "ctx a" not in result["output"]
    assert len(scripted.get("/api/sessions", params={"project_id": p["id"]}).json()) == before         # the subagents' conversations are gone, only their reports remain
    assert any(e["type"] == "tool_call" and e.get("subagent") == 2 and e["agent"] == "subagent-2" for e in evs)
    child_system = next(m[0]["content"] for m in scripted.sent if "You are a subagent" in m[0]["content"])
    assert "ctx a" in next(m[1]["content"] for m in scripted.sent if "You are a subagent" in m[0]["content"] and "file a" in m[1]["content"])
    assert "delegate_task" not in child_system and "clarify" not in child_system and "You are a subagent" in child_system        # (a subagent is told nothing about planning, asking or delegating)


def test_a_subagent_cannot_ask_the_user_and_its_permissions_are_the_users(scripted):
    p, s = setup_chat(scripted, "deleg2", "approval")
    with scripted.websocket_connect(f"/ws/sessions/{s['id']}") as ws:
        ws.receive_json()
        ws.send_json({"type": "prompt", "content": "SPLIT the work"})
        asks = []
        while True:
            e = ws.receive_json()
            if e["type"] == "permission_request":
                asks.append(e)
                ws.send_json({"type": "permission_response", "id": e["id"], "decision": "reject" if len(asks) > 1 else "once"})
            if e["type"] == "run_end":
                break
    assert {a["agent"] for a in asks} == {"subagent-1", "subagent-2"} and all(a["action"] == "create_file" for a in asks)       # each write asked, naming the subagent
    assert sorted(f.name for f in (scripted.tmp / "deleg2").glob("*.txt")) in (["a.txt"], ["b.txt"])      # one was approved, one rejected


def test_a_subagent_that_asks_is_told_to_use_its_judgment_and_cannot_exceed_its_parent(scripted):
    p, s = setup_chat(scripted, "deleg3")
    evs = run_prompt(scripted, s["id"], "SPLIT and ASKING")
    out = next(e for e in evs if e["type"] == "tool_result" and e["name"] == "delegate_task")["output"]
    assert not any(e["type"] == "permission_request" for e in evs) and "Blocked" in out or "cannot ask" in out or "not available" in out
    # a role never gives more than the parent has: this agent has no delete_file restriction but a restricted agent is clamped
    assert orch.DELEGATE_ROLES["explore"] and "run_command" not in orch.DELEGATE_ROLES["write"] and "delegate_task" not in orch.DELEGATE_ROLES["full"]
