"""/api/browser/*: the Browser tool's probe and "open in my browser". Only the app itself may call them."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.system import web

REAL_CLIENT = httpx.AsyncClient


@pytest.fixture
def client(tmp_path):
    """Addressed the way the real app is (127.0.0.1), which the local-caller check requires."""
    with TestClient(create_app(tmp_path / "z.db"), base_url="http://127.0.0.1:8765") as c:
        yield c


@pytest.fixture
def served(monkeypatch):
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<title>Dev server</title>")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler), **kw))
    return seen


def test_probe_answers_for_the_app_itself(client, served):
    r = client.get("/api/browser/probe", params={"url": "http://localhost:5173/"})
    assert r.status_code == 200 and r.json()["title"] == "Dev server" and r.json()["frameable"] is True
    assert served == ["http://localhost:5173/"]


def test_probe_reports_a_bad_address_as_a_message(client, served):
    r = client.get("/api/browser/probe", params={"url": "file:///etc/passwd"})
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["kind"] == "invalid" and served == []


@pytest.mark.parametrize("headers", [{"origin": "https://evil.example"}, {"host": "evil.example"}, {"origin": "http://localhost.evil.example"}])
def test_a_web_page_cannot_make_this_computer_fetch_an_address(client, served, headers):
    assert client.get("/api/browser/probe", params={"url": "http://192.168.0.1/"}, headers=headers).status_code == 403
    assert served == []


def test_the_apps_own_origins_are_allowed(client, served):
    for origin in ("http://localhost:1420", "tauri://localhost", "http://tauri.localhost", "http://127.0.0.1:8765"):
        assert client.get("/api/browser/probe", params={"url": "http://localhost:3000/"}, headers={"origin": origin}).status_code == 200


def test_open_external_launches_the_opener_for_web_addresses_only(client, monkeypatch):
    calls = []
    monkeypatch.setattr(web, "open_in_browser", lambda url: calls.append(url))
    assert client.post("/api/browser/open-external", json={"url": "https://example.com/"}).json() == {"ok": True}
    assert calls == ["https://example.com/"]
    monkeypatch.undo()
    r = client.post("/api/browser/open-external", json={"url": "javascript:alert(1)"})
    assert r.status_code == 400


def test_open_external_is_for_the_app_only_and_reports_a_missing_opener(client, monkeypatch):
    assert client.post("/api/browser/open-external", json={"url": "https://example.com/"}, headers={"origin": "https://evil.example"}).status_code == 403
    monkeypatch.setattr(web.shutil, "which", lambda n: None)
    r = client.post("/api/browser/open-external", json={"url": "https://example.com/"})
    assert r.status_code == 501 and "xdg-utils" in r.json()["detail"]
