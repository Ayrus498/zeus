"""A chat can start with a saved agent (instructions, tool limits) and the agent can load skills."""
import asyncio

from app.agents.engine import AgentEngine, AgentSpec
from app.toolchain.engine import ToolEngine, ollama_tools
from app.workspace import agentkit
from app.workspace.sessions import SessionManager


class Prov:
    base_url = "http://fake"

    def __init__(self, script):
        self.script, self.seen = list(script), []

    async def show(self, model): return {"capabilities": ["tools"], "parameters": ""}

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        self.seen.append((messages, tools))
        t = self.script.pop(0)
        yield {"message": {"content": t.get("content", ""), "tool_calls": t.get("tool_calls")}}
        yield {"done": True, "prompt_eval_count": 1, "eval_count": 1, "eval_duration": 1}


def call(tool, **a): return {"function": {"name": tool, "arguments": a}}


def run(harness, db, script, spec, skills=None, text="do the thing"):
    h = harness("trusted")
    h.ctx.skills = (lambda: skills) if skills is not None else None
    s = SessionManager(db).create(h.ctx.project["id"], model="m", num_ctx=16384)
    h.ctx.session_id = s["id"]
    prov = Prov(script)
    asyncio.run(AgentEngine(db, prov, ToolEngine()).run(h.ctx, s, text, spec))
    return h, prov


def system_of(prov, i=0):
    return prov.seen[i][0][0]["content"]


def test_the_agents_instructions_reach_the_system_prompt(harness, db):
    a = {"name": "Reviewer", "instructions": "Always answer in haiku {not a format field}."}
    h, prov = run(harness, db, [{"content": "ok"}], AgentSpec(persona=agentkit.persona(a)), text="hello")
    assert "## Agent: Reviewer" in system_of(prov) and "Always answer in haiku {not a format field}." in system_of(prov)


def test_an_agent_can_only_call_its_tools(harness, db, ws_dir):
    spec = AgentSpec(tools=[t for t in ollama_tools() if t["function"]["name"] == "read_file"], allowed={"read_file"})
    h, prov = run(harness, db, [{"tool_calls": [call("create_file", path="x.txt", content="hi", reason="r")]}, {"content": "done"}], spec)
    res = [e for e in h.events if e["type"] == "tool_result"][0]
    assert not res["ok"] and "not available to this agent" in res["output"] and not (ws_dir / "x.txt").exists()
    assert [t["function"]["name"] for t in prov.seen[0][1]] == ["read_file"]                 # and it is only shown that one


def test_skills_are_listed_and_loaded_on_demand(harness, db):
    skills = [{"slug": "release-notes", "name": "Release Notes", "description": "How we write release notes", "instructions": "Group by feature."}]
    spec = AgentSpec(tools=ollama_tools(skills=True), skills_note=agentkit.skills_note(skills))
    h, prov = run(harness, db, [{"tool_calls": [call("use_skill", name="release-notes")]}, {"content": "done"}], spec, skills)
    assert "release-notes: How we write release notes" in system_of(prov) and "use_skill" in system_of(prov)
    res = [e for e in h.events if e["type"] == "tool_result"][0]
    assert res["ok"] and "Group by feature." in res["output"]
    assert "Group by feature." in str(prov.seen[1][0])                                        # the next model turn sees the instructions


def test_an_unknown_skill_says_what_exists(harness, db):
    skills = [{"slug": "a", "name": "A", "description": "", "instructions": "x"}]
    h, _ = run(harness, db, [{"tool_calls": [call("use_skill", name="nope")]}, {"content": "ok"}], AgentSpec(tools=ollama_tools(skills=True)), skills)
    out = [e for e in h.events if e["type"] == "tool_result"][0]
    assert not out["ok"] and "Available skills: a" in out["output"]


def test_skills_are_not_offered_when_there_are_none():
    assert "use_skill" not in [t["function"]["name"] for t in ollama_tools()]
    assert "use_skill" in [t["function"]["name"] for t in ollama_tools(skills=True)]
    assert agentkit.skills_note([]) == ""


def test_the_skill_list_is_not_shown_on_turns_without_tools(harness, db):
    skills = [{"slug": "a", "name": "A", "description": "d", "instructions": "x"}]
    h, prov = run(harness, db, [{"content": "hi there"}], AgentSpec(skills_note=agentkit.skills_note(skills)), skills, text="hi")        # a greeting: no tools this turn
    assert "use_skill" not in system_of(prov)
