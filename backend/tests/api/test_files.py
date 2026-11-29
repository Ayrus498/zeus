"""The file tree's actions: serving a project's pages to the Browser tool, opening with the system, and create / rename / delete."""
import shutil
from pathlib import Path

import pytest

from app.core import config
from app.system import fileops

from .scripted_ollama import MODEL, api, project  # noqa: F401


@pytest.fixture
def proj(api, monkeypatch):
    calls = []
    monkeypatch.setattr(fileops, "open_default", lambda p: calls.append(("open", p.name)))
    monkeypatch.setattr(fileops, "reveal", lambda p: calls.append(("reveal", p.name)))
    monkeypatch.setattr(fileops, "apps_for", lambda p: [{"id": "firefox.desktop", "name": "Firefox"}])
    monkeypatch.setattr(fileops, "open_with", lambda p, a: calls.append(("with", a)) if a == "firefox.desktop" else (_ for _ in ()).throw(ValueError("that application is not available for this file")))
    monkeypatch.setattr(fileops, "trash", lambda p: (shutil.rmtree(p) if p.is_dir() else p.unlink()) or True)
    p = project(api, "site")
    root = Path(p["path"])
    (root / "index.html").write_text("<h1>Hello</h1><link rel=stylesheet href=style.css>")
    (root / "style.css").write_text("h1{color:red}")
    (root / "sub").mkdir()
    (root / "sub" / "page.html").write_text("<p>sub</p>")
    (root / "notes.txt").write_text("my notes")
    (root / ".zeus").mkdir()
    (root / ".zeus" / "secret.json").write_text("{}")
    s = api.post("/api/sessions", json={"project_id": p["id"], "model": MODEL}).json()
    api.pj, api.root, api.sid, api.calls = p, root, s["id"], calls
    return api


# ------------------------------------------------------------------ serving pages to the Browser tool
def test_a_page_and_what_it_refers_to_are_served_with_a_sandbox(proj):
    r = proj.get(f"/api/sessions/{proj.sid}/serve/index.html")
    assert r.status_code == 200 and "<h1>Hello</h1>" in r.text and r.headers["content-type"].startswith("text/html")
    assert "sandbox allow-scripts" in r.headers["content-security-policy"] and "allow-same-origin" not in r.headers["content-security-policy"]
    css = proj.get(f"/api/sessions/{proj.sid}/serve/style.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")


def test_a_folder_serves_its_index_and_missing_files_are_404(proj):
    assert "Hello" in proj.get(f"/api/sessions/{proj.sid}/serve/").text
    assert proj.get(f"/api/sessions/{proj.sid}/serve/nope.html").status_code == 404
    assert proj.get(f"/api/sessions/{proj.sid}/serve/sub").status_code == 404                 # no index.html there


def test_serving_stays_inside_the_project_and_out_of_dot_zeus(proj):
    assert proj.get(f"/api/sessions/{proj.sid}/serve/.zeus/secret.json").status_code == 403
    assert proj.get(f"/api/sessions/{proj.sid}/serve/..%2F..%2Fetc%2Fpasswd").status_code in (403, 404)
    assert proj.get(f"/api/sessions/{proj.sid}/serve/%2Fetc%2Fpasswd").status_code in (403, 404)
    assert proj.get("/api/sessions/99999/serve/index.html").status_code == 404


def test_only_the_app_itself_may_ask_for_a_page(proj):
    assert proj.get(f"/api/sessions/{proj.sid}/serve/index.html", headers={"origin": "https://evil.example"}).status_code == 403


def test_a_chat_without_a_folder_serves_its_own_folder(api):
    s = api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()
    ws = config.chat_workspace(s["id"])
    ws.mkdir(parents=True)
    (ws / "index.html").write_text("<p>from the chat's folder</p>")
    assert "from the chat's folder" in api.get(f"/api/sessions/{s['id']}/serve/index.html").text


# ------------------------------------------------------------------ the operating system
def test_open_reveal_and_open_with(proj):
    base = f"/api/projects/{proj.pj['id']}/os"
    assert proj.post(base, json={"path": "notes.txt", "action": "open"}).json() == {"ok": True}
    assert proj.post(base, json={"path": "sub", "action": "reveal"}).status_code == 200
    assert proj.get(f"{base}/apps", params={"path": "index.html"}).json() == {"apps": [{"id": "firefox.desktop", "name": "Firefox"}]}
    assert proj.post(base, json={"path": "index.html", "action": "app", "app": "firefox.desktop"}).status_code == 200
    assert proj.post(base, json={"path": "index.html", "action": "app", "app": "evil.desktop"}).status_code == 400
    assert proj.calls == [("open", "notes.txt"), ("reveal", "sub"), ("with", "firefox.desktop")]


def test_os_actions_are_refused_outside_the_project_and_from_other_sites(proj):
    base = f"/api/projects/{proj.pj['id']}/os"
    assert proj.post(base, json={"path": "../x", "action": "open"}).status_code == 400
    assert proj.post(base, json={"path": "missing", "action": "open"}).status_code == 404
    assert proj.post(base, json={"path": "notes.txt", "action": "format"}).status_code == 422
    assert proj.post(base, json={"path": "notes.txt", "action": "open"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert proj.calls == []


# ------------------------------------------------------------------ create, rename, delete
def fs(proj, **b):
    return proj.post(f"/api/projects/{proj.pj['id']}/fs", json=b)


def test_create_a_file_and_a_folder(proj):
    assert fs(proj, op="create_file", path="docs/new.md").json() == {"ok": True, "path": "docs/new.md"}
    assert (proj.root / "docs" / "new.md").read_text() == ""
    assert fs(proj, op="create_folder", path="assets").status_code == 200 and (proj.root / "assets").is_dir()
    assert fs(proj, op="create_file", path="notes.txt").status_code == 409
    assert fs(proj, op="create_file", path=".zeus/x").status_code == 400
    assert fs(proj, op="create_file", path="../outside.txt").status_code == 400


def test_rename(proj):
    assert fs(proj, op="rename", path="notes.txt", to="todo.txt").json()["path"] == "todo.txt"
    assert (proj.root / "todo.txt").read_text() == "my notes" and not (proj.root / "notes.txt").exists()
    assert fs(proj, op="rename", path="todo.txt", to="index.html").status_code == 409
    assert fs(proj, op="rename", path="todo.txt", to="a/b").status_code == 400
    assert fs(proj, op="rename", path="todo.txt", to="..").status_code == 400
    assert fs(proj, op="rename", path="sub", to="pages").status_code == 200 and (proj.root / "pages" / "page.html").exists()


def test_delete_moves_to_the_trash_and_shows_in_changes(proj):
    r = fs(proj, op="delete", path="notes.txt").json()
    assert r == {"ok": True, "path": "notes.txt", "trashed": True} and not (proj.root / "notes.txt").exists()
    ch = proj.get(f"/api/projects/{proj.pj['id']}/changes").json()
    assert any(c["path"] == "notes.txt" and c["status"] == "deleted" for c in ch)
    assert fs(proj, op="delete", path="sub").status_code == 200 and not (proj.root / "sub").exists()


def test_the_project_folder_dot_git_and_dot_zeus_cannot_be_deleted(proj):
    (proj.root / ".git").mkdir()
    assert fs(proj, op="delete", path=".git").status_code == 400
    assert fs(proj, op="delete", path=".zeus/secret.json").status_code == 400
    assert fs(proj, op="delete", path="missing.txt").status_code == 404
    assert fs(proj, op="delete", path="../x").status_code == 400
    assert (proj.root / ".zeus" / "secret.json").exists()


def test_read_only_projects_and_other_sites_cannot_change_files(proj):
    proj.put(f"/api/projects/{proj.pj['id']}/permissions", json={"mode": "read_only", "custom": {}})
    assert fs(proj, op="delete", path="notes.txt").status_code == 403 and (proj.root / "notes.txt").exists()
    proj.put(f"/api/projects/{proj.pj['id']}/permissions", json={"mode": "approval", "custom": {}})
    r = proj.post(f"/api/projects/{proj.pj['id']}/fs", json={"op": "delete", "path": "notes.txt"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403 and (proj.root / "notes.txt").exists()


def test_a_chat_without_a_folder_has_nothing_to_change(api):
    s = api.post("/api/sessions", json={"project_id": None, "model": MODEL}).json()
    assert api.post(f"/api/projects/{s['project_id']}/fs", json={"op": "create_file", "path": "x.txt"}).status_code == 400


# ------------------------------------------------------------------ the system helpers
def test_apps_listing_parses_gio_and_only_offers_listed_applications(tmp_path, monkeypatch):
    d = tmp_path / "apps"
    d.mkdir()
    (d / "firefox.desktop").write_text("[Desktop Entry]\nType=Application\nName=Firefox\n")
    (d / "hidden.desktop").write_text("[Desktop Entry]\nType=Application\nName=Hidden\nNoDisplay=true\n")
    monkeypatch.setattr(fileops, "APP_DIRS", (d,))
    monkeypatch.setattr(fileops.shutil, "which", lambda n: f"/usr/bin/{n}")
    out = "Registered applications:\n\tfirefox.desktop\n\thidden.desktop\n\tmissing.desktop\nRecommended applications:\n\tfirefox.desktop\n"
    monkeypatch.setattr(fileops.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": out, "returncode": 0})())
    f = tmp_path / "a.html"
    f.write_text("x")
    assert fileops.apps_for(f) == [{"id": "firefox.desktop", "name": "Firefox"}]
    with pytest.raises(ValueError):
        fileops.open_with(f, "hidden.desktop")
    spawned = []
    monkeypatch.setattr(fileops, "_spawn", spawned.append)
    fileops.open_with(f, "firefox.desktop")
    assert spawned == [["gtk-launch", "firefox.desktop", str(f)]]


def test_trash_falls_back_to_removal_without_gio(tmp_path, monkeypatch):
    monkeypatch.setattr(fileops.shutil, "which", lambda n: None)
    f = tmp_path / "x.txt"
    f.write_text("x")
    assert fileops.trash(f) is False and not f.exists()
    d = tmp_path / "dir"
    (d / "in").mkdir(parents=True)
    assert fileops.trash(d) is False and not d.exists()
