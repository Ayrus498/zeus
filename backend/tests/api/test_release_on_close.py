"""Closing the app gives back what it holds: running work is stopped and the models it loaded leave GPU/VRAM/RAM (never one somebody else loaded)."""
from fastapi.testclient import TestClient

from app.api.main import create_app


class FakeProvider:
    def __init__(self, held):
        self.held, self.unloaded, self.used = held, [], set()

    async def running(self):
        return [{"name": n} for n in self.held]

    async def unload(self, name):
        self.unloaded.append(name)
        self.held.remove(name)


def build(tmp_path, monkeypatch):
    from app.core import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return create_app(tmp_path / "z.db")


def test_provider_release_frees_only_the_models_it_loaded():
    from app.modelconnectors.ollama.provider import OllamaProvider
    import asyncio
    p = OllamaProvider("http://127.0.0.1:1")
    fake = FakeProvider(["mine:1b", "theirs:7b"])
    p.running, p.unload = fake.running, fake.unload
    p.used = {"mine:1b", "gone:1b"}
    assert asyncio.run(p.release()) == ["mine:1b"] and fake.unloaded == ["mine:1b"] and p.used == set()


def test_release_endpoint_unloads_and_is_local_only(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch)
    fake = FakeProvider(["mine:1b"])
    ctx = app.state.ctx
    ctx.ollama.running, ctx.ollama.unload, ctx.ollama.used = fake.running, fake.unload, {"mine:1b"}
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    assert c.post("/api/system/release", headers={"origin": "https://evil.example"}).status_code == 403
    r = c.post("/api/system/release")
    assert r.status_code == 200 and r.json() == {"stopped": 0, "unloaded": ["mine:1b"]}
    assert c.post("/api/system/release").json()["unloaded"] == []                        # twice is harmless


def test_shutdown_hook_releases(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch)
    fake = FakeProvider(["mine:1b"])
    ctx = app.state.ctx
    ctx.ollama.running, ctx.ollama.unload, ctx.ollama.used = fake.running, fake.unload, {"mine:1b"}
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        pass                                                                              # leaving the context runs the shutdown hooks
    assert fake.unloaded == ["mine:1b"]
