"""The changes of a file, like git diff: against the version before the last change an agent made, else against git's last commit."""
import shutil
import subprocess
from pathlib import Path

import pytest

from .scripted_ollama import MODEL, api, project  # noqa: F401


def save(api, pid, path, content, overwrite=False):
    r = api.post(f"/api/projects/{pid}/files", json={"path": path, "content": content, "overwrite": overwrite})
    assert r.status_code == 200, r.text


def test_the_diff_is_against_the_version_before_the_last_agent_change(api):
    p = project(api, "d1")
    save(api, p["id"], "a.py", "x = 1\ny = 2\n")
    save(api, p["id"], "a.py", "x = 1\ny = 3\nz = 4\n", overwrite=True)
    d = api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "a.py"}).json()
    assert d["source"] == "agent" and "-y = 2" in d["diff"] and "+y = 3" in d["diff"] and "+z = 4" in d["diff"] and "a/a.py" in d["diff"] and "last change" in d["note"]


def test_a_file_an_agent_created_shows_as_all_new(api):
    p = project(api, "d2")
    save(api, p["id"], "n.txt", "hello\n")
    d = api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "n.txt"}).json()
    assert d["source"] == "agent" and d["diff"].count("\n+") >= 1 and "+hello" in d["diff"] and "created" in d["note"]


@pytest.mark.skipif(not shutil.which("git"), reason="git is not installed")
def test_without_a_recorded_change_git_is_the_previous_version(api):
    p = project(api, "d3")
    root = Path(p["path"])
    g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=root, check=True, capture_output=True)  # noqa: E731
    g("init", "-q")
    (root / "t.py").write_text("one\ntwo\n")
    g("add", "-A")
    g("commit", "-q", "-m", "first")
    (root / "t.py").write_text("one\nTWO\n")                                                      # changed by hand, not by an agent
    d = api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "t.py"}).json()
    assert d["source"] == "git" and "-two" in d["diff"] and "+TWO" in d["diff"]
    (root / "u.py").write_text("untracked\n")
    d = api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "u.py"}).json()
    assert d["source"] == "new" and "+untracked" in d["diff"]
    (root / "same.py").write_text("s\n")
    g("add", "-A")
    g("commit", "-q", "-m", "second")
    d = api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "same.py"}).json()
    assert d["source"] == "git" and d["diff"] == "" and "same as" in d["note"]


def test_nothing_is_known_and_bad_paths_are_refused(api):
    p = project(api, "d4")
    (Path(p["path"]) / "k.txt").write_text("plain\n")
    d = api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "k.txt"}).json()
    assert d["source"] == "none" and d["diff"] == "" and "no earlier version" in d["note"]
    assert api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "../x"}).status_code in (400, 403)
    assert api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "missing.txt"}).status_code == 404
    (Path(p["path"]) / "b.bin").write_bytes(b"\x00\x01\x02")
    assert api.get(f"/api/projects/{p['id']}/file/diff", params={"path": "b.bin"}).status_code == 415
