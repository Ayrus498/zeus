import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTES_DB", str(tmp_path / "t.db"))
    from notes_api.main import app
    return TestClient(app)


def test_create_and_get(client):
    r = client.post("/notes", json={"title": "Milk", "body": "2 litres"})
    assert r.status_code == 201
    note = r.json()
    assert note["title"] == "Milk" and note["body"] == "2 litres" and isinstance(note["id"], int)
    g = client.get(f"/notes/{note['id']}")
    assert g.status_code == 200 and g.json() == note


def test_body_defaults_to_empty(client):
    assert client.post("/notes", json={"title": "x"}).json()["body"] == ""


def test_title_validation(client):
    assert client.post("/notes", json={"title": "", "body": "b"}).status_code == 422
    assert client.post("/notes", json={"title": "   ", "body": "b"}).status_code == 422
    assert client.post("/notes", json={"title": "x" * 101}).status_code == 422
    assert client.post("/notes", json={"title": "x" * 100}).status_code == 201


def test_missing_note(client):
    assert client.get("/notes/999").status_code == 404
    assert client.delete("/notes/999").status_code == 404


def test_list_and_filter(client):
    for t in ("Buy Milk", "Call Bob", "milk run"):
        client.post("/notes", json={"title": t})
    all_ = client.get("/notes").json()
    assert [n["title"] for n in all_] == ["Buy Milk", "Call Bob", "milk run"]
    assert [n["title"] for n in client.get("/notes", params={"q": "MILK"}).json()] == ["Buy Milk", "milk run"]


def test_delete(client):
    i = client.post("/notes", json={"title": "gone"}).json()["id"]
    assert client.delete(f"/notes/{i}").status_code == 204
    assert client.get(f"/notes/{i}").status_code == 404


def test_databases_are_separate(tmp_path, monkeypatch):
    from notes_api.main import app
    monkeypatch.setenv("NOTES_DB", str(tmp_path / "a.db"))
    c = TestClient(app)
    c.post("/notes", json={"title": "in a"})
    monkeypatch.setenv("NOTES_DB", str(tmp_path / "b.db"))
    assert c.get("/notes").json() == []
