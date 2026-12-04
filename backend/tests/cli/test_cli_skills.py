"""`zeus --cli`: the /skills command, the memory targets and how skill events are shown."""
import io

from rich.console import Console

from app.cli.app import ALIAS, COMMANDS
from app.cli.commands import skills as sv
from app.cli.ui.cards import THEME
from app.cli.ui.render import Renderer

KIT = {"auto_skills": True, "project": True, "agents": [], "skills": [
    {"slug": "test-writing", "name": "Writing tests", "description": "Write automated tests", "scope": "builtin", "tags": ["test"], "applies_to": [], "triggers": ["tests", "pytest"], "instructions": "## Procedure\n1. read", "path": "/b/test-writing/SKILL.md"},
    {"slug": "deploy", "name": "Deploy", "description": "How we deploy", "scope": "project", "tags": ["ops"], "applies_to": ["node"], "triggers": ["deploy"], "instructions": "1. make deploy", "path": "/p/.zeus/skills/deploy/SKILL.md"},
]}


def text(renderable) -> str:
    buf = io.StringIO()
    Console(file=buf, width=120, color_system=None, theme=THEME).print(renderable)
    return buf.getvalue()


def test_the_command_and_its_alias_exist():
    assert "skills" in COMMANDS and ALIAS["skill"] == "skills" and "/skills try" in COMMANDS["skills"][1]


def test_the_list_shows_every_skill_with_its_source_and_marks_the_used_ones():
    out = text(sv.skills_table(KIT, used=["deploy"]))
    assert "/test-writing" in out and "built in" in out and "/deploy" in out and "this project" in out and "for node" in out and "← used" in out
    assert "2 available" in out and "chosen automatically: on" in out and "/skills try" in out
    assert "off" in text(sv.skills_table({**KIT, "auto_skills": False}))


def test_a_skill_is_found_by_name_slug_or_a_unique_prefix():
    assert sv.find(KIT["skills"], "Writing tests")["slug"] == "test-writing"
    assert sv.find(KIT["skills"], "/deploy")["slug"] == "deploy"
    assert sv.find(KIT["skills"], "test")["slug"] == "test-writing"
    assert sv.find(KIT["skills"], "nope") is None and sv.find(KIT["skills"], "") is None


def test_one_skill_is_shown_with_its_triggers_and_instructions():
    out = text(sv.skill_view(KIT["skills"][0]))
    assert "Writing tests" in out and "Triggers: tests, pytest" in out and "## Procedure" in out and "/b/test-writing/SKILL.md" in out


def test_the_preview_names_the_skills_and_why():
    p = {"auto_skills": True, "project_types": ["python"], "request_types": ["test"], "picked": [{"slug": "test-writing", "name": "Writing tests", "scope": "builtin", "score": 16, "why": ["“tests”", "tag test"]}]}
    out = text(sv.preview_view(p))
    assert "python" in out and "Writing tests" in out and "score 16" in out and "tag test" in out
    assert "No skill matches" in text(sv.preview_view({**p, "picked": []})) and "Automatic choice is off" in text(sv.preview_view({**p, "auto_skills": False}))


def test_a_draft_is_shown_with_the_model_and_the_warnings():
    d = {"name": "Release notes", "description": "Write release notes", "triggers": ["release"], "tags": ["docs"], "applies_to": [], "instructions": "## Procedure\n1. read the log"}
    out = text(sv.draft_view(d, ["It has no triggers."], "qwen3-coder:30b"))
    assert "Release notes" in out and "written by qwen3-coder:30b" in out and "any project" in out and "! It has no triggers." in out


def test_a_memory_store_is_shown_with_its_usage():
    m = {"target": "user", "label": "About you", "entries": ["Prefers short answers"], "chars": 21, "limit": 1375, "percent": 2, "path": "/h/.zeus/memories/USER.md", "text": ""}
    assert "Prefers short answers" in text(sv.memory_target_view(m)) and "21 of 1,375 characters (2%)" in text(sv.memory_target_view(m))
    assert "Nothing in" in text(sv.memory_target_view({**m, "entries": []})) and "/memory user add" in text(sv.memory_target_view({**m, "entries": []}))


def render(*events):
    buf = io.StringIO()
    r = Renderer(Console(file=buf, width=110, force_terminal=True, color_system=None, theme=THEME))
    for ev in events:
        r.handle(ev)
    return buf.getvalue()


def test_the_engines_choice_and_memory_writes_are_shown_in_the_stream():
    out = render({"type": "skills_used", "skills": [{"slug": "test-writing", "name": "Writing tests", "scope": "builtin", "why": ["“tests”", "tag test", "x"]}]})
    assert "skills" in out and "Writing tests" in out and "“tests”, tag test" in out
    assert "your profile" in render({"type": "memory_saved", "note": "Prefers short answers", "added": True, "target": "user", "action": "add"})
    assert "Zeus-Agent's notes" in render({"type": "memory_saved", "note": "x", "added": True, "target": "notes", "action": "add"})
    assert "updated project memory" in render({"type": "memory_saved", "note": "x", "added": True, "target": "project", "action": "patch"})
    assert "already in project memory" in render({"type": "memory_saved", "note": "x", "added": False})
    assert "saved the skill" in render({"type": "skill_saved", "name": "Deploy", "scope": "project", "slug": "deploy"})


def test_the_plan_the_subagents_and_what_was_learned_are_shown_in_the_stream():
    out = render({"type": "todo_updated", "todos": [{"id": "1", "content": "Look around", "status": "completed"}, {"id": "2", "content": "Build it", "status": "in_progress"},
                                                     {"id": "3", "content": "Test it", "status": "pending", "parent": "2"}]})
    assert "plan 1/3" in out and "☑ Look around" in out and "▶ Build it" in out and "☐   Test it" in out
    out = render({"type": "subagent", "index": 1, "status": "started", "goal": "Count the files", "role": "explore"}, {"type": "subagent", "index": 1, "status": "completed", "summary": "12 files"})
    assert "subagent 1" in out and "(explore) Count the files" in out and "completed" in out and "12 files" in out
    assert render({"type": "skill_saved", "name": "X", "scope": "project", "slug": "x", "learned": True}) == ""              # the "Learned: ..." notice says it, once
    assert render({"type": "memory_saved", "note": "x", "added": True, "target": "user", "action": "add", "learned": True}) == ""
    assert "improved the skill" in render({"type": "skill_saved", "name": "X", "scope": "project", "slug": "x", "patched": True})

