"""Skills chosen by the engine: what is on offer, how a request and a project are read, the choice, the local-model creator, and the wiring into a run."""
import pytest

from app.memory import user_memory
from app.workspace import agentkit, skillgen, skillselect as ss

from ..api.scripted_ollama import MODEL, api, project, run_prompt  # noqa: F401


# ------------------------------------------------------------------ what comes with Zeus-Agent
def test_the_builtin_skills_are_listed_read_only_and_can_be_replaced():
    skills = {s["slug"]: s for s in agentkit.list_skills(None)}
    assert {"python-project", "node-project", "test-writing", "debugging", "code-review", "git-workflow", "documentation", "refactoring", "web-page", "rest-api"} <= set(skills)
    sk = skills["test-writing"]
    assert sk["scope"] == "builtin" and sk["readonly"] is True and "test" in sk["triggers"] and "## Procedure" in sk["instructions"]
    assert skills["python-project"]["applies_to"] == ["python"]
    with pytest.raises(agentkit.KitError, match="cannot be deleted"):
        agentkit.delete("skill", "builtin", None, "test-writing")


def test_every_builtin_skill_is_well_formed():
    for s in agentkit.list_skills(None):
        assert s["description"] and s["triggers"] and s["tags"] and 200 < len(s["instructions"]) < 2500, s["slug"]
        assert all(h in s["instructions"] for h in ("## When to Use", "## Procedure", "## Pitfalls", "## Verification")), s["slug"]


def test_a_user_skill_replaces_a_builtin_one_with_the_same_name(ws_dir):
    agentkit.save("skill", "user", None, "Test writing", "My own rules", "1. Use unittest only", triggers=["tests"], tags=["test"])
    mine = next(s for s in agentkit.list_skills(str(ws_dir)) if s["slug"] == "test-writing")
    assert mine["scope"] == "user" and mine["instructions"].startswith("1. Use unittest")
    agentkit.save("skill", "project", str(ws_dir), "Test writing", "Project rules", "1. Use pytest-bdd", overwrite=True)
    assert next(s for s in agentkit.list_skills(str(ws_dir)) if s["slug"] == "test-writing")["scope"] == "project"


def test_triggers_tags_and_applies_to_are_saved_and_read_back(ws_dir):
    e = agentkit.save("skill", "project", str(ws_dir), "Deploy", "Deploy it", "1. Run make deploy", triggers=["Deploy", "ship it", "deploy"], tags=["ops"], applies_to=["Node", "python"])
    assert e["triggers"] == ["deploy", "ship it"] and e["tags"] == ["ops"] and e["applies_to"] == ["node", "python"]
    text = (ws_dir / ".zeus" / "skills" / "deploy" / "SKILL.md").read_text()
    assert "triggers: deploy, ship it" in text and "applies_to: node, python" in text


# ------------------------------------------------------------------ reading a project and a request
def test_project_types_come_from_files(tmp_path):
    (tmp_path / "pyproject.toml").write_text("")
    (tmp_path / "index.html").write_text("")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.ts").write_text("")
    assert ss.project_types(str(tmp_path)) == {"python", "web", "typescript", "node"}
    assert ss.project_types(None) == set() and ss.project_types(str(tmp_path / "missing")) == set()


def test_request_types_come_from_words():
    assert ss.request_types("The app crashes with a traceback") == {"fix"}
    assert ss.request_types("add tests and a README") == {"test", "docs"}
    assert ss.request_types("explain recursion") == set()
    assert "web" in ss.request_types("make a landing page with html and css")


# ------------------------------------------------------------------ the choice
def pick(prompt, path=None):
    return [(p["skill"]["slug"]) for p in ss.select(agentkit.list_skills(None), prompt, path)]


def test_each_kind_of_request_gets_its_skill():
    assert pick("write unit tests for my calculator with pytest") == ["test-writing"]
    assert pick("the app crashes with a traceback when I run it") == ["debugging"]
    assert pick("make me a landing page website") == ["web-page"]
    assert pick("create a REST API with fastapi for todos")[0] == "rest-api"
    assert pick("write a README for this") == ["documentation"]
    assert pick("review my code, look over this pull request")[0] == "code-review"


def test_small_talk_and_unrelated_requests_get_none():
    assert pick("explain recursion") == [] and pick("hello there") == [] and pick("") == []


def test_the_project_decides_between_languages(tmp_path):
    node, py = tmp_path / "n", tmp_path / "p"
    for d, f in ((node, "package.json"), (py, "pyproject.toml")):
        d.mkdir()
        (d / f).write_text("{}")
    assert "node-project" in pick("set up a new project and add a dependency", str(node))                                # in a node folder the request needs no \"node\"
    assert "python-project" in pick("set up a new project and add a dependency", str(py))
    assert "python-project" not in pick("set up a new project and add a dependency", str(node))
    assert "python-project" not in pick("set up a new node project with express")                    # the request says node and there is no folder: not the python skill
    assert "python-project" in pick("set up a new python project")
    assert "python-project" not in pick("add a pip dependency and set up the venv", str(node))      # a node project: a python skill does not apply


def test_at_most_three_and_best_first():
    picked = ss.select(agentkit.list_skills(None), "fix the bug, add tests, review it, update the README, refactor and commit", None)
    assert len(picked) == 3 and picked == sorted(picked, key=lambda p: (-p["score"], p["skill"]["name"].lower()))
    assert all(p["score"] >= ss.MIN_SCORE for p in picked) and all(p["why"] for p in picked)


def test_the_block_is_bounded_and_names_each_skill():
    picked = ss.select(agentkit.list_skills(None), "fix the bug, add tests, review it", None)
    block = ss.render_block(picked)
    assert block.count("### Skill:") == len(picked) and "never override the user's request" in block and len(block) < ss.BLOCK_CHARS + 600
    assert ss.render_block([]) == ""
    assert ss.summary(picked)[0].keys() >= {"slug", "name", "scope", "score", "why"}


def test_a_skill_with_no_triggers_still_matches_by_its_description():
    custom = {"slug": "release-notes", "name": "Release notes", "description": "Write release notes from the git history and changelog entries", "scope": "user",
              "instructions": "1. x", "triggers": [], "tags": [], "applies_to": []}
    assert ss.select([custom], "please write release notes from the git history and the changelog entries") != []
    assert ss.select([custom], "please write release notes") == []                                   # too little in common


# ------------------------------------------------------------------ the creator (a local model writes the skill)
REPLY = """Sure! Here is the skill:

```markdown
---
name: Release notes
description: Write release notes from the git history
triggers: Release Notes, changelog, release
tags: docs, git
applies_to:
---
## When to Use
The user asks for release notes.

## Procedure
1. Run git_status and read the log since the last tag.
2. Group the changes and write them to RELEASE_NOTES.md.

## Pitfalls
- Do not invent changes.

## Verification
Every line matches a commit.
```"""


def test_a_models_reply_becomes_a_clean_draft():
    d = skillgen.parse(REPLY)
    assert d["name"] == "Release notes" and d["triggers"] == ["release notes", "changelog", "release"] and d["tags"] == ["docs", "git"] and d["applies_to"] == []
    assert d["instructions"].startswith("## When to Use") and "```" not in d["instructions"]


def test_a_reply_without_a_header_still_gives_a_draft():
    d = skillgen.parse("# Deploy checklist\n1. Run the tests\n2. Run make deploy")
    assert d["name"] == "Deploy checklist" and "make deploy" in d["instructions"]


def test_the_lint_points_at_weak_drafts():
    weak = {"name": "", "description": "", "triggers": [], "tags": [], "applies_to": [], "instructions": "do it"}
    w = " ".join(skillgen.lint(weak))
    assert "no name" in w and "no description" in w and "no triggers or tags" in w and "very short" in w and "numbered procedure" in w
    assert skillgen.lint(skillgen.parse(REPLY)) == []


def test_the_request_to_the_model_carries_the_format_the_project_and_existing_names(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    m = skillgen.messages("how we release", str(tmp_path), agentkit.list_skills(None), "user: ship it\nassistant: done")
    assert "triggers:" in m[0]["content"] and "Example of a good skill" in m[0]["content"]
    assert "node" in m[1]["content"] and "test-writing" in m[1]["content"] and "ship it" in m[1]["content"] and "how we release" in m[1]["content"]


# ------------------------------------------------------------------ through the API
def test_the_kit_lists_builtin_skills_and_the_auto_setting(api):
    kit = api.get("/api/kit").json()
    assert kit["auto_skills"] is True and any(s["scope"] == "builtin" and s["readonly"] for s in kit["skills"])
    assert api.put("/api/kit/settings", json={"auto_skills": False}).json() == {"auto_skills": False, "learning": True}
    assert api.get("/api/kit").json()["auto_skills"] is False
    api.put("/api/kit/settings", json={"auto_skills": True})


def test_preview_says_which_skills_a_prompt_would_use(api):
    p = project(api, "calc")
    (api.tmp / "calc" / "pyproject.toml").write_text("")
    r = api.get("/api/skills/preview", params={"prompt": "write pytest tests for the calculator", "project_id": p["id"]}).json()
    assert r["project_types"] == ["python"] and "test" in r["request_types"] and [x["slug"] for x in r["picked"]] == ["test-writing"]
    assert api.get("/api/skills/preview", params={"prompt": "hello"}).json()["picked"] == []


def test_a_skill_with_triggers_is_saved_through_the_api(api):
    r = api.post("/api/skills", json={"scope": "user", "name": "Deploy", "description": "Deploy it", "instructions": "1. make deploy", "triggers": ["deploy"], "tags": ["ops"], "applies_to": ["node"]})
    assert r.status_code == 200 and r.json()["triggers"] == ["deploy"] and r.json()["applies_to"] == ["node"]


def test_the_creator_asks_the_chosen_model_and_returns_a_draft_without_saving(api, monkeypatch):
    from app.modelconnectors.ollama.provider import OllamaProvider
    seen = {}

    async def chat_once(self, model, messages, num_ctx=None, options=None, think=None):
        seen.update(model=model, messages=messages)
        return REPLY
    monkeypatch.setattr(OllamaProvider, "chat_once", chat_once)
    r = api.post("/api/skills/generate", json={"description": "write release notes from git history", "model": MODEL})
    assert r.status_code == 200
    j = r.json()
    assert seen["model"] == MODEL and "release notes" in seen["messages"][1]["content"]
    assert j["draft"]["name"] == "Release notes" and j["draft"]["triggers"][0] == "release notes" and j["warnings"] == [] and j["model"] == MODEL
    assert [s["slug"] for s in api.get("/api/kit").json()["skills"] if s["scope"] != "builtin"] == []      # nothing was saved


def test_the_creator_can_learn_from_a_conversation(api, monkeypatch):
    from app.modelconnectors.ollama.provider import OllamaProvider
    seen = {}

    async def chat_once(self, model, messages, num_ctx=None, options=None, think=None):
        seen["user"] = messages[1]["content"]
        return REPLY
    monkeypatch.setattr(OllamaProvider, "chat_once", chat_once)
    p = project(api, "learn")
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    run_prompt(api, s["id"], "hello there, please greet me")
    r = api.post("/api/skills/generate", json={"session_id": s["id"], "project_id": p["id"]})
    assert r.status_code == 200 and "greet me" in seen["user"] and "A conversation where this kind of task was done" in seen["user"]


def test_the_creator_explains_what_is_missing(api):
    assert api.post("/api/skills/generate", json={}).status_code == 400
    assert api.post("/api/skills/generate", json={"description": "x"}).status_code == 400                    # no model chosen and no default
    assert api.post("/api/skills/generate", json={"session_id": 99999}).status_code == 404


# ------------------------------------------------------------------ wired into a run
def test_a_matching_request_gets_its_skill_in_the_prompt_and_the_pages_are_told(api):
    p = project(api, "calc")
    (api.tmp / "calc" / "pyproject.toml").write_text("")
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    evs = run_prompt(api, s["id"], "please write pytest tests for my calculator")
    used = next(e for e in evs if e["type"] == "skills_used")
    assert [x["slug"] for x in used["skills"]] == ["test-writing"] and used["skills"][0]["why"]
    system = api.seen[-1][0]["content"]
    assert "### Skill: Writing tests" in system and "## Procedure" in system and "never override the user's request" in system


def test_small_talk_and_the_off_switch_add_no_skills(api):
    p = project(api, "calc2")
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    assert not any(e["type"] == "skills_used" for e in run_prompt(api, s["id"], "hello there"))
    assert "### Skill:" not in api.seen[-1][0]["content"]
    api.put("/api/kit/settings", json={"auto_skills": False})
    evs = run_prompt(api, s["id"], "please write pytest tests for my calculator")
    assert not any(e["type"] == "skills_used" for e in evs) and "### Skill:" not in api.seen[-1][0]["content"]


def test_a_skill_named_by_the_user_is_not_chosen_twice(api):
    p = project(api, "calc3")
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    evs = run_prompt(api, s["id"], "[Skill: Writing tests]\n1. do it\n\n---\nwrite pytest tests")
    assert not any(e["type"] == "skills_used" for e in evs)


def test_what_is_remembered_about_you_is_in_the_prompt(api):
    user_memory.add("user", "Prefers short answers")
    user_memory.add("notes", "The laptop has 16 GB of RAM")
    p = project(api, "calc4")
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    run_prompt(api, s["id"], "hello there")
    system = api.seen[-1][0]["content"]
    assert "USER PROFILE (who the user is)" in system and "Prefers short answers" in system and "MEMORY (your own notes across projects)" in system and "16 GB" in system
