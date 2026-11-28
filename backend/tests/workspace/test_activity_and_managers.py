"""The SQL the API routes used to write now lives with the classes that own the tables. These tests pin what those methods do."""
import json

import pytest

from app.core.database import Database
from app.workspace.activity import Activity
from app.workspace.projects import ProjectManager
from app.workspace.sessions import SessionManager


@pytest.fixture
def world(tmp_path):
    db = Database(":memory:")
    projects, sessions = ProjectManager(db), SessionManager(db)
    d = tmp_path / "proj"
    d.mkdir()
    proj = projects.add(str(d))
    return db, projects, sessions, Activity(db), proj, sessions.create(proj["id"], model="m1")


def test_activity_keeps_changes_in_order_and_filters_by_session(world):
    db, _, sessions, act, proj, s1 = world
    s2 = sessions.create(proj["id"])
    act.record_change(s1["id"], proj["id"], "a.py", "create", None, "x")
    act.record_change(s2["id"], proj["id"], "a.py", "edit", "x", "y")
    act.record_change(s1["id"], proj["id"], "b.py", "create", None, "z")
    assert [c["path"] for c in act.changes(proj["id"])] == ["a.py", "a.py", "b.py"]
    assert [c["path"] for c in act.changes(proj["id"], s1["id"])] == ["a.py", "b.py"]
    both = act.changes_of(proj["id"], "a.py")
    assert [(c["op"], c["before"], c["after"]) for c in both] == [("create", None, "x"), ("edit", "x", "y")]
    assert [c["op"] for c in act.changes_of(proj["id"], "a.py", s2["id"])] == ["edit"]
    assert act.changes_of(proj["id"], "nope.py") == []


def test_activity_lists_executions_newest_first_and_limits_to_100(world):
    db, _, _, act, proj, s1 = world
    for i in range(105):
        db.x("INSERT INTO executions(session_id,project_id,command,started,status) VALUES(?,?,?,?,?)", (s1["id"], proj["id"], f"cmd{i}", float(i), "done"))
    rows = act.executions(proj["id"])
    assert len(rows) == 100 and rows[0]["command"] == "cmd104"
    assert act.executions(proj["id"], session_id=999999) == []


def test_project_manager_lookups_and_permissions(world):
    db, projects, _, _, proj, _ = world
    assert projects.by_path(proj["path"])["id"] == proj["id"] and projects.by_path("/nowhere") is None
    assert projects.row(proj["id"])["path"] == proj["path"] and projects.row(999) is None
    assert proj["path"] in projects.paths()
    projects.set_permissions(proj["id"], "custom", {"run_command": "deny"})
    row = projects.row(proj["id"])
    assert row["permission_mode"] == "custom" and json.loads(row["custom_permissions"]) == {"run_command": "deny"}


def test_session_manager_project_summary_and_missions(world, tmp_path):
    db, projects, sessions, _, proj, s = world
    changed = []
    sessions.files = type("F", (), {"schedule": staticmethod(changed.append), "remove_session": staticmethod(lambda sid: None)})()
    sid = s["id"]
    assert sessions.by_uid(s["uid"])["id"] == sid and sessions.by_uid("nope") is None
    other = tmp_path / "other"
    other.mkdir()
    p2 = projects.add(str(other))
    sessions.set_project(sid, p2["id"])
    assert sessions.get(sid)["project_id"] == p2["id"] and changed == [sid]
    db.x("UPDATE sessions SET summary='s', summary_msgs=4, summary_updated=1.0 WHERE id=?", (sid,))
    sessions.clear_summary(sid)
    r = sessions.get(sid)
    assert (r["summary"], r["summary_msgs"], r["summary_updated"]) == (None, 0, None)
    assert sessions.missions(sid) == []


def test_database_delete_setting(world):
    db = world[0]
    db.set_setting("k", "v")
    db.delete_setting("k")
    assert db.get_setting("k") is None
    db.delete_setting("never-set")                                                     # not an error
