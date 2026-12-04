"""A phase that fails the same way twice moves to a stronger installed model; a change request's diff gets a second opinion; neither is ever the only gate."""
import asyncio
from types import SimpleNamespace

import pytest

from app.agents.router import build_profile
from app.orchestrator import modelchoice, review
from app.orchestrator.pipeline import Pipeline
from app.orchestrator.runlog import RunLog
from app.orchestrator.stages import BY_N
from app.workspace.sessions import SessionManager

GB = 10**9
M = {"qwen2.5-coder:7b": (5 * GB, ["tools"]), "qwen3-coder:30b": (19 * GB, ["tools"]), "llama3.2:1b": (1 * GB, ["tools"]), "huge-coder:405b": (240 * GB, ["tools"]), "plain-coder:34b": (20 * GB, [])}


def profs(*names):
    return [build_profile(n, M[n][0], False, M[n][1]) for n in names]


def test_stronger_picks_a_bigger_installed_model_that_fits_and_calls_tools():
    p = profs(*M)
    assert modelchoice.stronger(p, "qwen2.5-coder:7b", "coding", 24 * GB, 32 * GB).name == "qwen3-coder:30b"      # not the 405b (too big here), not the one without tools
    assert modelchoice.stronger(p, "qwen3-coder:30b", "coding", 24 * GB, 32 * GB) is None                           # nothing clearly stronger fits
    assert modelchoice.stronger(profs("qwen2.5-coder:7b", "llama3.2:1b"), "qwen2.5-coder:7b", "coding", 24 * GB, 32 * GB) is None   # a smaller one is not an escalation


def test_an_unknown_current_model_has_nothing_stronger():
    assert modelchoice.stronger(profs("qwen3-coder:30b"), "not-installed:7b", "coding", 24 * GB, 32 * GB) is None


def test_a_long_diff_keeps_every_changed_file():
    big = "".join(f"--- a/f{i}.py\n+++ b/f{i}.py\n" + "+line\n" * 600 for i in range(4))
    out = review.fit_diff(big, 3000)
    assert all(f"--- a/f{i}.py" in out for i in range(4)) and len(out) <= 3200


def test_the_verdict_of_the_reviewer_is_read_and_unclear_answers_do_not_block():
    assert review.parse('Sure. {"applied": false, "reason": "the header is still blue"}') == (False, "the header is still blue")
    assert review.parse('{"applied": true, "reason": "ok"}') == (True, "ok")
    for bad in ("", "I think so", '{"applied": "maybe"}', "{not json}"):
        assert review.parse(bad) is None


def test_the_diff_shows_what_changed_in_source_files_only(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "src" / "app.py").write_text("color = 'blue'\n")
    (tmp_path / "docs" / "n.md").write_text("a\n")
    snap = review.snapshot(tmp_path, "docs")
    assert list(snap) == ["src/app.py"]
    (tmp_path / "src" / "app.py").write_text("color = 'purple'\n")
    (tmp_path / "docs" / "n.md").write_text("b\n")
    d = review.diff_since(tmp_path, "docs", snap)
    assert "-color = 'blue'" in d and "+color = 'purple'" in d and "docs" not in d


class Stub:
    """A Pipeline whose agent and check are scripted: what each attempt reports, which model it ran with."""

    def __init__(self, tmp_path, db, checks, verdicts=None):
        sm = SessionManager(db)
        pid = db.x("INSERT INTO projects(name,path,last_opened) VALUES('p',?,0)", (str(tmp_path),))
        self.session = sm.create(pid, model="small")
        self.models, self.checks, self.verdicts, self.asked = [], list(checks), list(verdicts or []), []
        self.reverts = []
        self.emitted = []

        async def revert_since(ctx, since, reason=""):
            self.reverts.append(since)
            return {"restored": [], "deleted": [], "skipped": [], "denied": []}
        self.engine = SimpleNamespace(db=db, provider=SimpleNamespace(chat_once=self.chat_once), tools=SimpleNamespace(revert_since=revert_since))
        self.p = Pipeline(self.engine)
        self.p._agent_run = self.agent_run
        self.p._check = lambda store, st, events, before, previous="": self.checks.pop(0)
        self.store = SimpleNamespace(root=tmp_path, docs_rel="docs", load=lambda: {"models": {}, "stages": {"5": {"change": "make it purple"}}}, log=lambda *a, **k: None)
        self.tmp = tmp_path
        (tmp_path / "src").mkdir(exist_ok=True)
        (tmp_path / "src" / "a.py").write_text("x = 1\n")

    async def agent_run(self, ctx, session, spec, prompt, st, log, run, model, extra=None):
        self.models.append(model)
        (self.tmp / "src" / "a.py").write_text(f"x = {len(self.models) + 1}\n")           # every attempt changes the code (the hard check passes)
        return []

    async def chat_once(self, model, messages, num_ctx=None, options=None, think=None):
        self.asked.append(model)
        return self.verdicts.pop(0)

    async def heal(self, escalate=None):
        self.p.escalate = escalate
        async def emit(e):
            self.emitted.append(e)
        ctx = SimpleNamespace(emit=emit, sandbox=None, session_id=self.session["id"])
        return await self.p._self_heal(ctx, self.session, SimpleNamespace(), "PROMPT", BY_N[5], RunLog(self.tmp / "r"), "20261203-000000-abcd", "small", self.store, "", "")


async def test_the_same_failure_twice_switches_to_a_stronger_model_with_a_fresh_count(tmp_path, db):
    s = Stub(tmp_path, db, [(False, "boom")] * 3 + [(True, "")], ["{}"])

    async def esc(role, current):
        return "big" if current == "small" else None
    ok, reason = await s.heal(esc)
    assert ok and s.models == ["small", "small", "big", "big"]                                                  # two tries, then the stronger model, which also gets its own chances
    assert db.one("SELECT model FROM sessions WHERE id=?", (s.session["id"],))["model"] == "big"


async def test_without_a_stronger_model_it_is_handed_over_after_three_identical_failures(tmp_path, db):
    s = Stub(tmp_path, db, [(False, "boom")] * 3)

    async def esc(role, current):
        return None
    ok, reason = await s.heal(esc)
    assert not ok and "handed to you" in reason and s.models == ["small"] * 3


async def test_a_pinned_model_is_not_replaced(tmp_path, db):
    s = Stub(tmp_path, db, [(False, "boom")] * 3)
    s.store.load = lambda: {"models": {"coding": "mine"}, "stages": {"5": {"change": "make it purple"}}}
    called = []

    async def esc(role, current):
        called.append(1)
        return "big"
    ok, _ = await s.heal(esc)
    assert not ok and not called and s.models == ["small"] * 3


async def test_the_reviewer_can_send_a_change_back_once_and_then_stays_out_of_the_way(tmp_path, db):
    s = Stub(tmp_path, db, [(True, ""), (True, "")], ['{"applied": false, "reason": "the header is still blue"}'])
    ok, reason = await s.heal()
    assert ok and len(s.models) == 2 and s.asked == ["small"]                                                   # asked once; the second attempt passes without another review


async def test_an_unclear_or_failed_review_does_not_block(tmp_path, db):
    s = Stub(tmp_path, db, [(True, "")], ["no idea"])
    ok, _ = await s.heal()
    assert ok and len(s.models) == 1


async def test_three_different_failures_also_switch_to_a_stronger_model_and_the_count_starts_again(tmp_path, db):
    s = Stub(tmp_path, db, [(False, "a"), (False, "b"), (False, "c"), (False, "d"), (False, "d"), (False, "d")])

    async def esc(role, current):
        return "big" if current == "small" else None
    ok, reason = await s.heal(esc)
    assert not ok and reason == "d" and s.models == ["small"] * 3 + ["big"] * 3                                   # three tries with each model (the six tries of a phase), then the human


async def test_code_that_does_not_compile_is_never_accepted_and_the_fix_gets_the_original_file(tmp_path, db):
    """Real failure: a 7B model wrote its own plan ("graph TD ...") into src/app.py during a change request."""
    s = Stub(tmp_path, db, [(True, ""), (True, "")], ['{"applied": true, "reason": "ok"}'])
    prompts = []

    async def agent(ctx, session, spec, prompt, st, log, run, model, extra=None):
        prompts.append(prompt)
        (tmp_path / "src" / "a.py").write_text("graph TD\n    A --> B\n" if len(prompts) == 1 else "x = 5\n")
        return []
    s.p._agent_run = agent
    ok, reason = await s.heal()
    assert ok and len(prompts) == 2
    assert "x = 1" in prompts[1] and "is not code" in prompts[1] and "src/a.py" in prompts[1]                  # the file as it was before, to restore from


async def test_an_attempt_that_left_broken_code_is_undone_before_the_next_one(tmp_path, db):
    s = Stub(tmp_path, db, [(True, ""), (True, "")], ['{"applied": true, "reason": "ok"}'])
    prompts = []

    async def revert_since(ctx, since, reason=""):
        s.reverts.append(since)
        (tmp_path / "src" / "a.py").write_text("x = 1\n")                                                    # (what the real undo does: the files go back)
        return {"restored": ["src/a.py"], "deleted": [], "skipped": [], "denied": []}
    s.engine.tools.revert_since = revert_since

    async def agent(ctx, session, spec, prompt, st, log, run, model, extra=None):
        prompts.append(prompt)
        (tmp_path / "src" / "a.py").write_text("graph TD\n" if len(prompts) == 1 else "x = 7\n")
        return []
    s.p._agent_run = agent
    ok, _ = await s.heal()
    assert ok and len(s.reverts) == 1 and "was undone" in prompts[1] and "src/a.py" in prompts[1]


def test_the_repair_prompt_says_which_round_was_undone():
    from app.orchestrator.repair import repair_prompt
    p = repair_prompt(3, "pytest", "FAILED", ["t::a"], {}, "spec", [{"round": 2, "failing": ["t::a", "t::b"], "changed": ["src/app.py"], "undone": True}])
    assert "made MORE tests fail" in p and "UNDONE" in p


async def test_fix_rounds_and_the_verdict_of_the_second_opinion_are_events(tmp_path, db):
    s = Stub(tmp_path, db, [(True, ""), (True, "")], ['{"applied": false, "reason": "the header is still the old one"}'])
    ok, _ = await s.heal()
    assert ok
    fixes = [e for e in s.emitted if e["type"] == "fix_round"]
    assert [(e["stage"], e["round"], e["max"]) for e in fixes] == [(5, 1, s.p.AUTO_FIXES)] and "not applied completely" in fixes[0]["reason"]
    verdict = next(e for e in s.emitted if e["type"] == "review_verdict")
    assert verdict["applied"] is False and "old one" in verdict["reason"] and verdict["stage"] == 5
