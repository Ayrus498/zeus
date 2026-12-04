"""Agents and skills are Markdown files: <project>/.zeus/{agents,skills} for one project, ~/.zeus/{agents,skills} for all."""
import pytest

from app.workspace import agentkit
from app.workspace.agentkit import KitError
from app.workspace.zeusdir import zeus_home


@pytest.fixture(autouse=True)
def no_builtin_skills(monkeypatch, tmp_path_factory):
    """These tests are about the skills a user and a project save; the ones that come with Zeus-Agent are tested in test_skills.py."""
    from app.workspace import agentkit
    monkeypatch.setattr(agentkit, "BUILTIN_DIR", tmp_path_factory.mktemp("nobuiltin"))



def test_an_agent_round_trips_through_its_file(ws_dir):
    a = agentkit.save("agent", "project", str(ws_dir), "Code Reviewer", "Reviews a diff", "Be strict.\nCheck edge cases.", "qwen3:8b", ["read_file", "list_files"])
    assert a["slug"] == "code-reviewer" and a["scope"] == "project"
    f = ws_dir / ".zeus" / "agents" / "code-reviewer.md"
    assert f.read_text().startswith("---\nname: Code Reviewer\ndescription: Reviews a diff\nmodel: qwen3:8b\ntools: read_file, list_files\n---\nBe strict.")
    got = agentkit.list_agents(str(ws_dir))
    assert [(x["name"], x["model"], x["tools"], x["instructions"]) for x in got] == [("Code Reviewer", "qwen3:8b", ["read_file", "list_files"], "Be strict.\nCheck edge cases.")]


def test_a_skill_lives_in_its_own_folder(ws_dir):
    agentkit.save("skill", "project", str(ws_dir), "Release Notes", "How we write release notes", "Group by feature.")
    assert (ws_dir / ".zeus" / "skills" / "release-notes" / "SKILL.md").read_text().endswith("Group by feature.\n")
    assert agentkit.list_skills(str(ws_dir))[0]["slug"] == "release-notes"


def test_user_scope_goes_to_the_zeus_home_and_is_visible_everywhere(ws_dir, tmp_path):
    agentkit.save("agent", "user", None, "Everywhere", "d", "Be brief.")
    assert (zeus_home() / "agents" / "everywhere.md").is_file()
    other = tmp_path / "other"
    other.mkdir()
    assert [a["slug"] for a in agentkit.list_agents(str(other))] == ["everywhere"] and [a["slug"] for a in agentkit.list_agents(None)] == ["everywhere"]


def test_a_project_entry_overrides_the_user_one_with_the_same_name(ws_dir):
    agentkit.save("skill", "user", None, "Style", "user", "USER RULES")
    agentkit.save("skill", "project", str(ws_dir), "Style", "project", "PROJECT RULES")
    assert [(s["scope"], s["instructions"]) for s in agentkit.list_skills(str(ws_dir))] == [("project", "PROJECT RULES")]
    assert [(s["scope"], s["instructions"]) for s in agentkit.list_skills(None)] == [("user", "USER RULES")]


def test_project_scope_needs_a_folder(tmp_path):
    with pytest.raises(KitError, match="project folder"):
        agentkit.save("agent", "project", None, "X", "d", "i")


@pytest.mark.parametrize("name,desc,body,msg", [("", "d", "i", "name"), ("***", "d", "i", "name"), ("ok", "d", "  ", "empty"), ("ok", "d", "x" * 20_001, "longer"), ("n" * 61, "d", "i", "limited")])
def test_bad_input_is_refused(ws_dir, name, desc, body, msg):
    with pytest.raises(KitError, match=msg):
        agentkit.save("agent", "project", str(ws_dir), name, desc, body)


def test_unknown_tools_are_refused_and_nothing_is_written(ws_dir):
    with pytest.raises(KitError, match="unknown tool"):
        agentkit.save("agent", "project", str(ws_dir), "A", "d", "i", None, ["read_file", "rm_rf"])
    assert not (ws_dir / ".zeus").exists()


def test_saving_twice_needs_overwrite(ws_dir):
    agentkit.save("agent", "project", str(ws_dir), "A", "d", "one")
    with pytest.raises(KitError, match="already exists"):
        agentkit.save("agent", "project", str(ws_dir), "A", "d", "two")
    agentkit.save("agent", "project", str(ws_dir), "A", "d", "two", overwrite=True)
    assert agentkit.list_agents(str(ws_dir))[0]["instructions"] == "two"


def test_names_cannot_escape_the_folder(ws_dir):
    a = agentkit.save("agent", "project", str(ws_dir), "../../evil", "d", "i")
    assert a["slug"] == "evil" and (ws_dir / ".zeus" / "agents" / "evil.md").is_file() and not (ws_dir.parent / "evil.md").exists()
    for bad in ["../x", "a/b", "", "..", "A B"]:
        with pytest.raises(KitError):
            agentkit.delete("agent", "project", str(ws_dir), bad)


def test_delete_removes_only_that_entry(ws_dir):
    agentkit.save("skill", "project", str(ws_dir), "One", "d", "i")
    agentkit.save("skill", "project", str(ws_dir), "Two", "d", "i")
    agentkit.delete("skill", "project", str(ws_dir), "one")
    assert [s["slug"] for s in agentkit.list_skills(str(ws_dir))] == ["two"]
    with pytest.raises(KitError, match="not found"):
        agentkit.delete("skill", "project", str(ws_dir), "one")
    agentkit.delete("skill", "project", str(ws_dir), "two")
    assert not (ws_dir / ".zeus" / "skills").exists()                        # no empty folder left behind


def test_symlinks_and_stray_files_are_ignored(ws_dir, tmp_path):
    d = ws_dir / ".zeus" / "agents"
    d.mkdir(parents=True)
    (tmp_path / "secret.md").write_text("---\nname: Leak\n---\nsecret")
    (d / "leak.md").symlink_to(tmp_path / "secret.md")
    (d / "notes.txt").write_text("x")
    (d / "Bad Name.md").write_text("---\nname: x\n---\ny")
    assert agentkit.list_agents(str(ws_dir)) == []


def test_a_file_without_a_header_is_all_instructions(ws_dir):
    d = ws_dir / ".zeus" / "agents"
    d.mkdir(parents=True)
    (d / "plain.md").write_text("Just be nice.\n")
    a = agentkit.list_agents(str(ws_dir))[0]
    assert a["name"] == "plain" and a["instructions"] == "Just be nice." and a["tools"] == []
