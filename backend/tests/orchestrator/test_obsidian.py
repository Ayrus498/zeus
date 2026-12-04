"""The pipeline's documents in Obsidian's format (orchestrator/obsidian.py) and the Doxygen skill used while coding."""
import re

import pytest

from app.orchestrator import obsidian as ob
from app.orchestrator.stages import BY_N, build_prompt
from app.orchestrator.state import Store
from app.system import fileops
from app.workspace import agentkit

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import DOC, approve, orch, run, settle  # noqa: F401


def store_of(tmp_path, pipeline="main"):
    return Store(str(tmp_path), pipeline)


def test_a_document_gets_properties_links_and_keeps_what_the_agent_wrote(tmp_path):
    st = store_of(tmp_path)
    out = ob.normalize("# Requirements\n\nThe app adds numbers.\n", st, 1, "calc")
    props, raw, body = ob.split(out)
    assert out.startswith("---\n") and props["title"] == "Requirements - calc" and props["stage"] == "1" and props["project"] == "calc" and props["pipeline"] == "main"
    assert "zeus/requirements" in props["tags"] and props["aliases"] == "[Requirements]" and re.match(r"\d{4}-\d\d-\d\d", props["created"]) and "updated" in props
    assert "## Related" in body and "[[02-system-spec]] (next)" in body and "[[index|Index]]" in body and body.startswith("# Requirements")
    again = ob.normalize(out, st, 1, "calc")
    assert again.count("## Related") == 1 and again.count("created:") == 1 and again.count("updated:") == 1                       # (running it again changes nothing but the date)
    own = ob.normalize("---\ntitle: My own title\ntags: [mine]\n---\n\n# X\n\nSee [[02-system-spec]].\n", st, 2, "calc")
    p2, _, b2 = ob.split(own)
    assert p2["title"] == "My own title" and p2["tags"] == "[mine]" and "## Related" not in b2                                   # the agent's own properties and links stay


def test_links_use_the_path_from_the_vault_so_pipelines_do_not_clash(tmp_path):
    main, other = store_of(tmp_path), store_of(tmp_path, "export-csv")
    assert ob.link(main, "01-srs.md") == "[[01-srs]]" and ob.link(other, "01-srs.md") == "[[export-csv/01-srs]]" and ob.link(other, "x.md", "Label") == "[[export-csv/x|Label]]"
    assert "[[export-csv/02-system-spec]] (next)" in ob.normalize("# A\n", other, 1, "p")


def test_the_index_lists_every_phase_with_its_status_and_a_map(tmp_path):
    st = store_of(tmp_path)
    st.write_doc("01-srs.md", "# S")
    st.write_doc("CHANGELOG.md", "# c")
    state = st.load()
    state["request"] = "A calculator\nwith history"
    state["stages"]["1"]["status"] = "approved"
    state["stages"]["2"]["status"] = "review"
    text = ob.index_text(st, state, "calc")
    assert text.startswith("---\ntitle: calc - index") and "> [!abstract] Request\n> A calculator with history" in text
    assert "| 1 | Requirements | [[01-srs]] | 🟢 approved |" in text and "| 2 | System design | 02-system-spec.md | 🟡 waiting for review |" in text      # a document that does not exist is not linked
    assert "```mermaid\nflowchart LR" in text and 'S1["1. Requirements"]:::approved' in text and "S1 --> S2" in text and "- [[CHANGELOG]]" in text


def test_the_index_and_vault_settings_are_written_once_and_never_override_the_users(tmp_path):
    st = store_of(tmp_path)
    state = st.load()
    ob.write_index(st, state, "calc")
    assert not (tmp_path / "docs" / "index.md").exists()                                                                      # no request yet: nothing to index
    state["request"] = "x"
    ob.write_index(st, state, "calc")
    assert (tmp_path / "docs" / "index.md").is_file() and '"newLinkFormat": "absolute"' in (tmp_path / "docs" / ".obsidian" / "app.json").read_text()
    (tmp_path / "docs" / ".obsidian" / "app.json").write_text('{"mine": true}')
    ob.write_index(st, state, "calc")
    assert (tmp_path / "docs" / ".obsidian" / "app.json").read_text() == '{"mine": true}'


def test_the_vault_address_names_the_docs_folder_or_one_note(tmp_path):
    assert ob.vault_uri("/home/me/my project").startswith("obsidian://open?path=%2Fhome%2Fme%2Fmy%20project%2Fdocs")
    assert ob.vault_uri("/p", "03-hld.md").endswith("%2Fp%2Fdocs%2F03-hld.md")


def test_the_prompt_asks_for_obsidian_markdown_and_the_building_stage_for_doxygen():
    p2, p5 = build_prompt(BY_N[2], "x", {}), build_prompt(BY_N[5], "x", {})
    assert "Obsidian-flavoured Markdown" in p2 and "[[01-srs]]" in p2 and "> [!warning] Risk" in p2 and "```mermaid" in p2
    assert "Doxygen" in p5 and "@brief" in p5 and "Doxyfile" in p5 and "Doxygen" not in p2


# ------------------------------------------------------------------ in a run
def test_a_finished_stage_document_is_in_obsidian_format_and_the_index_follows(orch):
    run(orch, 1)
    text = (orch.p / "docs" / "01-srs.md").read_text()
    assert text.startswith("---\n") and "stage: 1" in text and "## Related" in text and "# Title" in text
    index = (orch.p / "docs" / "index.md").read_text()
    assert "[[01-srs]]" in index and "🟡 waiting for review" in index
    approve(orch, 1)
    settle(orch)
    assert "🟢 approved" in (orch.p / "docs" / "index.md").read_text()
    for n in range(2, 8):
        run(orch, n)
        approve(orch, n)
    settle(orch)
    assert (orch.p / "docs" / "07-test-results.md").read_text().startswith("---\n") and "Verdict: PASSED" in (orch.p / "docs" / "07-test-results.md").read_text()
    links = set(re.findall(r"\[\[([^\]|]+)", "".join((orch.p / "docs" / f).read_text() for f in ("index.md", "01-srs.md", "02-system-spec.md"))))
    assert links and all((orch.p / "docs" / f"{name}.md").is_file() for name in links)                                         # every link points at a note that exists


def test_the_changelog_and_the_run_report_have_properties_too(orch):
    for n in range(1, 4):
        run(orch, n)
        approve(orch, n)
    settle(orch)
    orch.post(f"/api/orchestrator/{orch.pid}/change", json={"text": "tweak the wording", "from_stage": 1})
    assert (orch.p / "docs" / "CHANGELOG.md").read_text().startswith("---\ntitle: Changelog - ") and "zeus/changelog" in (orch.p / "docs" / "CHANGELOG.md").read_text()
    rid = orch.get(f"/api/orchestrator/{orch.pid}").json()["current_run"]
    orch.post(f"/api/orchestrator/{orch.pid}/runs/{rid}/report/export")
    assert (orch.p / "docs" / "08-run-report.md").read_text().startswith("---\ntitle: Run report - ")


@pytest.fixture
def opened(orch, monkeypatch):
    got = []
    monkeypatch.setattr(fileops, "open_obsidian", lambda uri: got.append(uri))
    orch.opened_uris = got
    return orch


def test_open_in_obsidian_opens_the_docs_vault_or_one_note(opened):
    run(opened, 1)
    r = opened.post(f"/api/orchestrator/{opened.pid}/obsidian", json={})
    assert r.status_code == 200 and r.json()["vault"].endswith("/docs") and opened.opened_uris[-1].startswith("obsidian://open?path=") and (opened.p / "docs" / "index.md").is_file()
    r = opened.post(f"/api/orchestrator/{opened.pid}/obsidian", json={"file": "01-srs.md"})
    assert r.status_code == 200 and opened.opened_uris[-1].endswith("01-srs.md")
    assert opened.post(f"/api/orchestrator/{opened.pid}/obsidian", json={"file": "nothing.md"}).status_code == 404
    assert opened.post(f"/api/orchestrator/{opened.pid}/obsidian", json={"file": "../../etc/passwd"}).status_code in (400, 404)
    assert opened.post(f"/api/orchestrator/{opened.pid}/obsidian", json={}, headers={"origin": "https://evil.example"}).status_code == 403


def test_only_obsidian_addresses_are_ever_handed_to_the_system():
    with pytest.raises(ValueError):
        fileops.open_obsidian("file:///etc/passwd")
    with pytest.raises(ValueError):
        fileops.open_obsidian("https://example.com")


# ------------------------------------------------------------------ the Doxygen skill
def test_the_doxygen_skill_comes_with_zeus_agent():
    sk = next(s for s in agentkit.list_skills(None) if s["slug"] == "doxygen")
    assert sk["scope"] == "builtin" and "@brief" in sk["instructions"] and "@param" in sk["instructions"] and "Doxyfile" in sk["instructions"] and "doxygen" in sk["tags"]


def test_the_implementation_and_debug_stages_always_get_the_doxygen_skill(orch):
    from app.orchestrator.pipeline import Pipeline
    from app.workspace import agentkit as ak

    class Ctx:
        skills = staticmethod(lambda: ak.list_skills(None))
    pl = Pipeline(orch.app.state.agent if hasattr(orch.app.state, "agent") else type("E", (), {"db": orch.app.state.db})())
    store = Store(str(orch.p))
    state = store.load()
    state["request"] = "a small python calculator"
    for n in (5, 9):
        assert "Doxygen comments" in [p["skill"]["name"] for p in pl.pick_skills(Ctx, store, state, n)]
    assert "Doxygen comments" not in [p["skill"]["name"] for p in pl.pick_skills(Ctx, store, state, 2)]


def test_the_obsidian_skill_comes_with_zeus_agent_and_the_document_phases_always_get_it(orch):
    from app.orchestrator.pipeline import Pipeline
    from app.workspace import agentkit as ak, skillselect
    sk = next(s for s in ak.list_skills(None) if s["slug"] == "obsidian-documents")
    assert sk["scope"] == "builtin" and "[[" in sk["instructions"] and "[!warning]" in sk["instructions"] and "mermaid" in sk["instructions"] and "properties" in sk["instructions"]

    class Ctx:
        skills = staticmethod(lambda: ak.list_skills(None))
    pl = Pipeline(type("E", (), {"db": orch.app.state.db})())
    store = Store(str(orch.p))
    state = store.load()
    state["request"] = "a small python calculator"
    names = {n: [p["skill"]["name"] for p in pl.pick_skills(Ctx, store, state, n)] for n in range(1, 10)}
    for n in (1, 2, 3, 4, 5, 6, 8):
        assert "Obsidian documents" in names[n], n
    assert "Obsidian documents" not in names[7] and "Obsidian documents" not in names[9]                              # (verification and the debugger write no document of their own)
    assert "Doxygen comments" in names[5] and "Doxygen comments" in names[9] and "Doxygen comments" not in names[1]
    assert [p["skill"]["slug"] for p in skillselect.select(ak.list_skills(None), "write my design notes as an obsidian vault with wikilinks", None)][:1] == ["obsidian-documents"]       # and a chat picks it when asked
