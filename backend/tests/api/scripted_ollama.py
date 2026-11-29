"""A scripted Ollama for API tests: the models it lists and how it answers, without a network or a model. `api` is a TestClient on an app that talks to it.

Behaviour is chosen by the last user message: "TOOL" streams a create_file call (hello.py), anything else streams "Hello from scripted ollama";
after a tool result it just answers."""
import time

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core import config
from app.modelconnectors.ollama.provider import OllamaProvider

MODEL = "scripted-coder:1b"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "SCRATCH_DIR", tmp_path / "data" / "no-folder")
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "data" / "workspace")
    seen: list = []                                                                      # every request the scripted model received (its messages)

    async def status(self):
        return {"connected": True, "version": "0.0.0-scripted", "endpoint": self.base_url}

    async def list_models(self):
        return [{"name": MODEL, "size": 800_000_000, "details": {"family": "qwen2"}}]

    async def show(self, name):
        return {"name": name, "architecture": "qwen2", "context_length": 32768, "template": "", "block_count": 24, "kv_heads": 2, "head_dim": 64,
                "capabilities": ["completion", "tools"], "parameters": "", "details": {"family": "qwen2"}}

    async def running(self):
        return []

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        seen.append(messages)
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if "TOOL" in last and tools and messages[-1]["role"] != "tool":
            yield {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "create_file", "arguments": {"path": "hello.py", "content": "print(1)", "reason": "test"}}}]}}
        else:
            yield {"message": {"role": "assistant", "content": "Hello from scripted ollama"}}
        yield {"done": True, "prompt_eval_count": 10, "eval_count": 5, "eval_duration": 50_000_000}
    for name, fn in (("status", status), ("list_models", list_models), ("show", show), ("running", running), ("chat_stream", chat_stream)):
        monkeypatch.setattr(OllamaProvider, name, fn)
    with TestClient(create_app(tmp_path / "z.db"), base_url="http://127.0.0.1:8765") as c:     # (the address the app really has: local-only routes check it)
        c.tmp, c.seen = tmp_path, seen
        yield c


def project(api, name="proj"):
    d = api.tmp / name
    d.mkdir(exist_ok=True)
    return api.post("/api/projects", json={"path": str(d)}).json()


def run_prompt(api, sid, text, timeout=60):
    evs = []
    with api.websocket_connect(f"/ws/sessions/{sid}") as ws:
        assert ws.receive_json()["type"] == "state"
        ws.send_json({"type": "prompt", "content": text})
        t0 = time.time()
        while time.time() - t0 < timeout:
            e = ws.receive_json()
            evs.append(e)
            if e["type"] == "run_end":
                return evs
    raise AssertionError("no run_end: " + str([e["type"] for e in evs]))
