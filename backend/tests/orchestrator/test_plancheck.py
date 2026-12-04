"""The plan check: IDs, acceptance criteria, traceability and test cases are checked by code, not by a model."""
from __future__ import annotations

from app.orchestrator import plancheck

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import orch  # noqa: F401

SRS = """# SRS
## 3. Functional requirements
- FR-1: When the user opens /, the system shall show the store.
  Acceptance: Given the server runs, when GET /, then the page is 200.
- FR-2: When an item is added, the system shall keep it in the cart.
  Acceptance: Given an empty cart, when POST /api/cart, then GET /api/cart lists it.
## 4. Non-functional requirements
- NFR-1: The page loads in under 2 seconds on localhost.
"""
SPEC = "# Spec\n## 5. Traceability\n- FR-1 -> web server\n- FR-2 -> cart module\n- NFR-1 -> web server\n"
LLD = SRS and "# LLD\n## 7. Test case plan\n- TC-1 | FR-1 | GET / | 200\n- TC-2 | FR-2 | POST then GET | item listed\n- TC-3 | NFR-1 | time GET / | under 2 s\n"
PLAN = "# Test plan\n## 2. Test cases\n- TC-1 GET /\n- TC-2 cart\n- TC-3 timing: dropped: not automatable\n## 3. Coverage matrix\n| FR-1 | TC-1 |\n| FR-2 | TC-2 |\n"
DOCS = {"01-srs.md": SRS, "02-system-spec.md": SPEC, "04-lld.md": LLD, "06-test-plan.md": PLAN}


def test_a_complete_plan_passes_every_check():
    assert [plancheck.check(n, DOCS) for n in (1, 2, 4, 6)] == ["", "", "", ""]
    assert plancheck.check(3, DOCS) == "" and plancheck.check(5, DOCS) == ""         # no check for the other phases


def test_requirements_need_ids_and_a_criterion_each():
    assert "no IDs" in plancheck.check(1, {"01-srs.md": "# SRS\nThe app shows a store.\n"})
    r = plancheck.check(1, {"01-srs.md": SRS.replace("- FR-2: When an item is added, the system shall keep it in the cart.\n  Acceptance: Given an empty cart, when POST /api/cart, then GET /api/cart lists it.\n", "- FR-2: The cart works.\n")})
    assert "FR-2" in r and "FR-1" not in r and "acceptance" in r
    assert "defined twice" in plancheck.check(1, {"01-srs.md": SRS + "- FR-1: again, the system shall x. Acceptance: given a then b.\n"})


def test_a_vague_non_functional_requirement_needs_a_number():
    r = plancheck.check(1, {"01-srs.md": SRS.replace("loads in under 2 seconds", "must be fast and user-friendly")})
    assert "NFR-1" in r and "vague" in r


def test_an_older_requirements_document_without_ids_is_not_failed_on_a_change_request():
    assert plancheck.check(1, {"01-srs.md": "# SRS\nplain text\n"}, lenient=True) == ""


def test_the_system_specification_must_trace_every_requirement():
    r = plancheck.check(2, {**DOCS, "02-system-spec.md": "# Spec\n- FR-1 -> web server\n"})
    assert "trace FR-2, NFR-1 " in r
    assert plancheck.check(2, {"01-srs.md": "# SRS\nold text\n", "02-system-spec.md": "x"}) == ""        # nothing promised, nothing to trace


def test_every_functional_requirement_needs_a_planned_test_case_that_cites_real_requirements():
    assert "no test case plan" in plancheck.check(4, {**DOCS, "04-lld.md": "# LLD\nnothing\n"})
    r = plancheck.check(4, {**DOCS, "04-lld.md": "# LLD\n- TC-1 | FR-1 | a | b\n"})
    assert "FR-2" in r and "FR-1" not in r
    r = plancheck.check(4, {**DOCS, "04-lld.md": LLD + "- TC-4 | covers nothing | a | b\n- TC-5 | FR-9 | a | b\n"})
    assert "TC-4" in r and "FR-9" in r


def test_the_test_plan_must_carry_every_planned_case_and_every_requirement():
    r = plancheck.check(6, {**DOCS, "06-test-plan.md": "# Test plan\n- TC-1 FR-1\n"})
    assert "TC-2" in r and "TC-3" in r and "FR-2" in r
    assert plancheck.check(6, {"01-srs.md": "old", "04-lld.md": "old", "06-test-plan.md": "x"}) == ""


async def test_a_planning_phase_with_an_incomplete_plan_is_sent_back_with_what_is_missing(tmp_path, db):
    """The requirements phase first writes numbered requirements without a criterion; the fix round names the gap and the second document passes."""
    import asyncio
    from types import SimpleNamespace

    from app.workspace.sessions import SessionManager
    from app.orchestrator.pipeline import Pipeline
    from app.orchestrator.runlog import RunLog
    from app.orchestrator.stages import BY_N
    from app.orchestrator.state import Store

    sm = SessionManager(db)
    pid = db.x("INSERT INTO projects(name,path,last_opened) VALUES('p',?,0)", (str(tmp_path),))
    session = sm.create(pid, model="m")
    store = Store(tmp_path)
    prompts: list[str] = []
    drafts = ["# SRS\n\n- FR-1: The shop shows items.\n" + "More words so that it counts as a written document. " * 2, SRS]

    async def agent_run(ctx, session, spec, prompt, st, log, run, model, extra=None):
        prompts.append(prompt)
        store.write_doc("01-srs.md", drafts[len(prompts) - 1])
        return [{"type": "run_end", "status": "completed"}]
    p = Pipeline(SimpleNamespace(db=db, provider=None, tools=SimpleNamespace()))
    p._agent_run = agent_run
    ctx = SimpleNamespace(emit=lambda e: asyncio.sleep(0), sandbox=None, session_id=session["id"])
    ok, reason = await p._self_heal(ctx, session, SimpleNamespace(), "PROMPT", BY_N[1], RunLog(tmp_path / "r"), "20261203-000000-abcd", "m", store, "", "")
    assert ok and len(prompts) == 2
    assert "no acceptance criterion for FR-1" in prompts[1] and "add exactly what is missing" in prompts[1]


def test_the_summary_shows_each_requirement_with_its_trace_cases_and_gaps():
    s = plancheck.summary(DOCS)
    r = {x["id"]: x for x in s["requirements"]}
    assert s["has_ids"] and s["gaps"] == {} and list(r) == ["FR-1", "FR-2", "NFR-1"]
    assert r["FR-1"] == {"id": "FR-1", "kind": "functional", "text": "When the user opens /, the system shall show the store.", "criterion": True, "traced": True, "cases": ["TC-1"], "written_up": True}
    assert r["NFR-1"]["kind"] == "non-functional" and r["NFR-1"]["cases"] == ["TC-3"]
    assert [(c["id"], c["covers"]) for c in s["cases"]] == [("TC-1", ["FR-1"]), ("TC-2", ["FR-2"]), ("TC-3", ["NFR-1"])]
    broken = plancheck.summary({**DOCS, "02-system-spec.md": "# Spec\n- FR-1 -> web server\n", "04-lld.md": "# LLD\n- TC-1 | FR-1 | a | b\n"})
    assert set(broken["gaps"]) == {"2", "4"} and not {x["id"]: x for x in broken["requirements"]}["FR-2"]["traced"]
    assert plancheck.summary({})["has_ids"] is False


def test_the_plan_route_reads_the_documents_of_the_pipeline(orch):
    orch.put(f"/api/orchestrator/{orch.pid}/docs/1", json={"text": SRS})
    s = orch.get(f"/api/orchestrator/{orch.pid}/plan").json()
    assert [x["id"] for x in s["requirements"]] == ["FR-1", "FR-2", "NFR-1"] and "2" in s["gaps"]
