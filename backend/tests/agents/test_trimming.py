"""A long run inside one turn is trimmed by token budget: the task and the latest steps stay, the older steps become one line each."""
import json

from app.agents.modelprefs import est_tokens
from app.agents.trimming import KEEP_RECENT, trim_to_budget


def step(i, big=4000):
    call = {"function": {"name": "read_file" if i % 2 else "create_file", "arguments": {"path": f"src/f{i}.py"}}}
    return [{"role": "assistant", "content": f"step {i} " + "thinking " * 200, "tool_calls": [call]}, {"role": "tool", "content": ("line\n" * big)[:big], "tool_name": call["function"]["name"]}]


def convo(n):
    msgs = [{"role": "system", "content": "RULES " * 50}, {"role": "user", "content": "TASK: make the header purple"}]
    for i in range(n):
        msgs += step(i)
    return msgs


def test_a_run_that_fits_is_left_alone():
    msgs = convo(2)
    out, info = trim_to_budget(msgs, 100_000)
    assert out == msgs and info["dropped"] == 0 and info["shortened"] == 0


def test_a_long_run_is_trimmed_to_the_budget_keeping_the_task_and_the_latest_steps():
    msgs = convo(60)
    assert est_tokens(msgs) > 100_000
    out, info = trim_to_budget(msgs, 24_000)
    assert est_tokens(out) <= 24_000 and info["after"] == est_tokens(out) and info["dropped"] > 0
    assert out[0] == msgs[0] and out[1] == msgs[1] and "make the header purple" in out[1]["content"]                 # instructions and task untouched
    assert out[-KEEP_RECENT:] == msgs[-KEEP_RECENT:]                                                                  # the newest messages whole
    digest = next(m for m in out if "removed the oldest" in (m.get("content") or ""))
    assert "create_file src/f28.py" in digest["content"] and "read_file src/f27.py" in digest["content"] and "the last 25" in digest["content"]     # what was dropped is still known, one line each


def test_a_tool_result_never_loses_its_call():
    out, _ = trim_to_budget(convo(60), 24_000)
    for i, m in enumerate(out):
        if m["role"] == "tool":
            assert out[i - 1]["role"] in ("assistant", "tool") and (out[i - 1]["role"] == "tool" or out[i - 1].get("tool_calls"))
    assert out[2]["role"] != "tool"


def test_old_tool_output_is_shortened_before_any_step_is_dropped():
    msgs = convo(12)
    need = est_tokens(msgs)
    out, info = trim_to_budget(msgs, int(need * 0.85))
    assert info["shortened"] > 0 and info["dropped"] == 0 and any("older output shortened" in (m.get("content") or "") for m in out)


def test_a_huge_task_keeps_its_start_and_end():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "START " + "x" * 200_000 + " END"}] + sum((step(i, 200) for i in range(10)), [])
    out, _ = trim_to_budget(msgs, 6000)
    assert est_tokens(out) <= 6000 and out[1]["content"].startswith("START") and out[1]["content"].endswith("END")


async def test_the_engine_sends_a_run_that_fits_the_model_window(harness, db):
    """A 32K-or-smaller model that has done sixty steps in one turn still gets a prompt that fits, with a notice saying what was trimmed."""
    from app.agents.engine import AgentEngine
    from app.toolchain.engine import ToolEngine
    from app.workspace.sessions import SessionManager
    from .test_mission import FakeProvider

    class Small(FakeProvider):
        async def show(self, model):
            return {"capabilities": ["tools"], "parameters": "", "context_length": 8192}

    h = harness("trusted")
    s = SessionManager(db).create(h.ctx.project["id"], model="m", num_ctx=8192)
    h.ctx.session_id = s["id"]
    eng = AgentEngine(db, Small([{"content": "Done."}], []), ToolEngine())
    eng._save(s["id"], "user", "user", "TASK: make the header purple")
    for i in range(60):
        call = [{"function": {"name": "read_file", "arguments": {"path": f"src/f{i}.py"}}}]
        eng._save(s["id"], "assistant", "assistant", f"reading {i}", tool_calls=call)
        eng._save(s["id"], "agent", "tool", "x" * 1100, tool_name="read_file")
    await eng.run(h.ctx, s, "now do it")
    sent = eng.provider.seen[0]
    assert est_tokens(sent) <= 8192 and "make the header purple" in json.dumps(sent) and "now do it" in sent[-1]["content"]
    assert any(e["type"] == "notice" and "trimmed it from" in e["text"] for e in h.events)


def test_after_a_trim_the_next_steps_fit_without_trimming_again_so_the_prompt_prefix_stays_the_same():
    msgs = convo(60)
    out, _ = trim_to_budget(msgs, 24_000)
    assert est_tokens(out) <= 24_000 * 0.75 + 200                                                               # trimmed to a little under the budget
    grown = out + step(60) + step(61)
    again, info = trim_to_budget(grown, 24_000)
    assert info["dropped"] == 0 and again[:len(out)] == out                                                     # (Ollama can reuse its cache of the unchanged start)


def test_shortened_output_keeps_its_last_lines_because_errors_are_there():
    msgs = convo(12)
    msgs[3] = {"role": "tool", "content": "start " + "noise\n" * 800 + "Traceback: the real error", "tool_name": "run_command"}
    out, _ = trim_to_budget(msgs, int(est_tokens(msgs) * 0.85))
    assert out[3]["content"].startswith("start") and out[3]["content"].endswith("the real error")


def test_a_huge_result_among_the_newest_messages_is_cut_as_a_last_resort():
    msgs = convo(3) + [{"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "run_command", "arguments": {"command": "pytest"}}}]},
                       {"role": "tool", "content": "line\n" * 40000, "tool_name": "run_command"}, {"role": "user", "content": "go on"}]
    out, _ = trim_to_budget(msgs, 6000)
    assert est_tokens(out) <= 6000 and out[-1]["content"] == "go on"
