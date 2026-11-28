"""POST /api/models/load: what the UI calls when a model or context size is chosen, and GET /api/models/load-state for its progress."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.modelconnectors.ollama.provider import OllamaError, OllamaProvider


@pytest.fixture
def api(tmp_path):
    app = create_app(tmp_path / "z.db")
    with TestClient(app) as c:
        c.put("/api/settings", json={"ollama_url": "http://127.0.0.1:9"})
        c.app_ = app
        yield c


@pytest.fixture
def ollama(monkeypatch):
    """A scripted Ollama: two installed models, `loaded` is what is in memory, `log` what it was asked."""
    st = {"loaded": ["old:1b"], "log": [], "fail": None}

    async def list_models(self):
        return [{"name": "qwen3:8b", "size": 1}, {"name": "old:1b", "size": 1}]

    async def running(self):
        return [{"name": n, "size": 1000, "size_vram": 1000 if n != "split:3b" else 250} for n in st["loaded"]]

    async def unload(self, model):
        st["log"].append(("unload", model))
        st["loaded"].remove(model)

    async def load(self, model, num_ctx=None):
        st["log"].append(("load", model, num_ctx))
        if st["fail"]:
            raise OllamaError(st["fail"])
        st["loaded"].append(model)
    for n, f in (("list_models", list_models), ("running", running), ("unload", unload), ("load", load)):
        monkeypatch.setattr(OllamaProvider, n, f)
    return st


def test_load_unloads_the_other_model_then_loads_and_reports_where_it_runs(api, ollama):
    r = api.post("/api/models/load", json={"model": "qwen3:8b", "num_ctx": 16384})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["ok"] and b["unloaded"] == ["old:1b"] and b["processor"] == "100% GPU" and b["kept_others"] is False
    assert ollama["log"] == [("unload", "old:1b"), ("load", "qwen3:8b", 16384)]
    assert api.get("/api/models/load-state").json()["phase"] == "ready"


def test_load_refuses_auto_and_models_that_are_not_installed(api, ollama):
    assert api.post("/api/models/load", json={"model": "auto"}).status_code == 400
    r = api.post("/api/models/load", json={"model": "ghost:1b"})
    assert r.status_code == 404 and "not installed" in r.json()["detail"] and ollama["log"] == []
    assert api.post("/api/models/load", json={"model": ""}).status_code == 400


def test_load_passes_ollamas_error_on_and_the_state_says_error(api, ollama):
    ollama["fail"] = "model requires more system memory"
    r = api.post("/api/models/load", json={"model": "qwen3:8b"})
    assert r.status_code == 502 and "requires more system memory" in r.json()["detail"]
    s = api.get("/api/models/load-state").json()
    assert s["phase"] == "error" and "requires more" in s["error"]


def test_a_conversation_that_is_answering_keeps_its_model_loaded(api, ollama):
    from app.toolchain.permissions import PermissionManager
    from app.workspace.runtime import SessionRuntime
    rt = SessionRuntime(1, PermissionManager("approval", {}))
    rt.task = asyncio.new_event_loop().create_future()                                # a task that has not finished: the conversation is answering
    assert rt.running is True
    api.app_.state.runtimes[1] = rt
    r = api.post("/api/models/load", json={"model": "qwen3:8b"}).json()
    assert r["kept_others"] is True and r["unloaded"] == [] and ollama["loaded"] == ["old:1b", "qwen3:8b"]




def test_the_state_is_idle_before_anything_is_loaded(api):
    assert api.get("/api/models/load-state").json() == {"phase": "idle"}


def test_loaded_lists_what_is_in_memory_and_where_it_runs(api, ollama):
    ollama["loaded"] = ["old:1b", "split:3b"]
    rows = api.get("/api/models/loaded").json()
    assert [(m["name"], m["processor"]) for m in rows["models"]] == [("old:1b", "100% GPU"), ("split:3b", "75%/25% CPU/GPU")]

