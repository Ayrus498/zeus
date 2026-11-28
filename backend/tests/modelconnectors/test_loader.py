"""Loading a model before the first prompt: the previous model leaves first, loads are one at a time, and the state says what is going on."""
import asyncio
import json

import httpx
import pytest

from app.modelconnectors.base import ConnectorError
from app.modelconnectors.loader import ModelLoader
from app.modelconnectors.ollama.provider import OllamaError, OllamaProvider

REAL_CLIENT = httpx.AsyncClient


class Fake:
    """A connector that records what it is asked and can be held in `load` to look at the state meanwhile."""
    def __init__(self, loaded=(), fail=None):
        self.loaded = list(loaded)
        self.calls: list[tuple] = []
        self.fail = fail
        self.gate: asyncio.Event | None = None
        self.entered = asyncio.Event()

    async def running(self):
        return [{"name": n, "size": 100, "size_vram": 100} for n in self.loaded]

    async def unload(self, name=None):
        self.calls.append(("unload", name))
        self.loaded.remove(name)

    async def load(self, name, num_ctx=None):
        self.calls.append(("load", name, num_ctx))
        self.entered.set()
        if self.gate:
            await self.gate.wait()
        if self.fail:
            raise self.fail
        self.loaded.append(name)


async def test_the_previous_model_is_unloaded_before_the_new_one_loads():
    p, ld = Fake(["old-a", "old-b"]), ModelLoader()
    res = await ld.load(p, "new", 16384)
    assert p.calls == [("unload", "old-a"), ("unload", "old-b"), ("load", "new", 16384)]
    assert res["unloaded"] == ["old-a", "old-b"] and res["running"]["name"] == "new"
    assert ld.snapshot()["phase"] == "ready"


async def test_the_model_that_is_already_loaded_is_not_unloaded():
    p = Fake(["same"])
    await ModelLoader().load(p, "same", None)
    assert [c[0] for c in p.calls] == ["load"]


async def test_keep_others_leaves_what_a_running_conversation_may_use():
    p = Fake(["busy-one"])
    res = await ModelLoader().load(p, "new", None, keep_others=True)
    assert ("unload", "busy-one") not in p.calls and res["unloaded"] == [] and p.loaded == ["busy-one", "new"]


async def test_the_state_follows_unloading_then_loading_then_ready():
    p, ld = Fake(["old"]), ModelLoader()
    p.gate = asyncio.Event()
    task = asyncio.create_task(ld.load(p, "new", 8192))
    await asyncio.wait_for(p.entered.wait(), 2)
    s = ld.snapshot()
    assert s["phase"] == "loading" and s["model"] == "new" and s["unloaded"] == ["old"]
    p.gate.set()
    await task
    assert ld.snapshot()["phase"] == "ready"


async def test_a_second_load_waits_for_the_first_and_then_unloads_what_it_loaded():
    p, ld = Fake(), ModelLoader()
    p.gate = asyncio.Event()
    first = asyncio.create_task(ld.load(p, "A", None))
    await asyncio.wait_for(p.entered.wait(), 2)
    second = asyncio.create_task(ld.load(p, "B", None))
    await asyncio.sleep(0.05)
    assert [c for c in p.calls if c[0] == "load"] == [("load", "A", None)]          # B has not started: A still holds the loader
    p.gate.set()
    await asyncio.gather(first, second)
    assert p.calls[-2:] == [("unload", "A"), ("load", "B", None)] and p.loaded == ["B"]


async def test_a_failed_load_says_why_and_does_not_leave_the_state_loading():
    p, ld = Fake(fail=ConnectorError("out of memory")), ModelLoader()
    with pytest.raises(ConnectorError, match="out of memory"):
        await ld.load(p, "big", None)
    assert ld.snapshot() == {"phase": "error", "model": "big", "error": "out of memory"}
    p.fail = RuntimeError("boom")                                                     # an engine bug is reported the same way
    with pytest.raises(ConnectorError, match="boom"):
        await ld.load(p, "big", None)
    assert ld.snapshot()["phase"] == "error"


async def test_ollama_load_sends_an_empty_generate_with_the_context_window(monkeypatch):
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.url.path, json.loads(req.content)))
        return httpx.Response(200, json={"done": True})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler), **kw))
    await OllamaProvider("http://x").load("qwen3:8b", 32768)
    assert seen == [("/api/generate", {"model": "qwen3:8b", "prompt": "", "stream": False, "options": {"num_ctx": 32768}})]


async def test_ollama_load_reports_the_engines_own_error(monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(lambda r: httpx.Response(500, json={"error": "model requires more system memory"})), **kw))
    with pytest.raises(OllamaError, match="requires more system memory"):
        await OllamaProvider("http://x").load("huge:70b")
