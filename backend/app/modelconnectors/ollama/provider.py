"""Ollama provider: model discovery, metadata, streaming chat."""
from __future__ import annotations

import json
import os
from typing import AsyncIterator

import httpx

from ..base import ConnectorError


class OllamaError(ConnectorError):
    pass


def read_timeout() -> float:
    """Seconds Zeus-Agent waits for the next piece of an answer before giving up (ZEUS_MODEL_TIMEOUT, default 30 minutes). A large model on a CPU or a small GPU can take many minutes to read a
    long prompt before its first word, and a timeout that is too short fails a stage that would have worked."""
    try:
        return max(30.0, float(os.environ.get("ZEUS_MODEL_TIMEOUT", "1800")))
    except ValueError:
        return 1800.0


class OllamaProvider:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.used: set[str] = set()          # the models this app asked Ollama to load (so closing frees those, and never one somebody else is using)

    def _client(self, timeout=10.0):
        return httpx.AsyncClient(base_url=self.base_url, timeout=timeout)

    async def status(self) -> dict:
        try:
            async with self._client(3.0) as c:
                r = await c.get("/api/version")
                r.raise_for_status()
                return {"connected": True, "version": r.json().get("version"), "endpoint": self.base_url}
        except Exception as e:
            return {"connected": False, "endpoint": self.base_url, "error": str(e) or type(e).__name__}

    async def list_models(self) -> list[dict]:
        try:
            async with self._client() as c:
                r = await c.get("/api/tags")
                r.raise_for_status()
        except Exception as e:
            raise OllamaError(f"cannot reach Ollama at {self.base_url}: {e}")
        out = []
        for m in r.json().get("models", []):
            d = m.get("details", {})
            out.append({"name": m["name"], "size": m.get("size", 0), "modified": m.get("modified_at"),
                        "family": d.get("family"), "parameter_size": d.get("parameter_size"),
                        "quantization": d.get("quantization_level")})
        return out

    async def show(self, name: str) -> dict:
        """Metadata incl. native context length, capabilities and KV-cache geometry."""
        try:
            async with self._client(20.0) as c:
                r = await c.post("/api/show", json={"model": name})
                if r.status_code == 404:
                    raise OllamaError(f"model '{name}' is not installed (try: ollama pull {name})")
                r.raise_for_status()
        except OllamaError:
            raise
        except Exception as e:
            raise OllamaError(str(e))
        j = r.json()
        info = j.get("model_info", {})
        arch = info.get("general.architecture", "")

        def g(suffix):
            v = info.get(f"{arch}.{suffix}")
            return v if isinstance(v, (int, float)) else None

        heads, kv = g("attention.head_count"), g("attention.head_count_kv") or g("attention.head_count")
        emb = g("embedding_length")
        key_len = g("attention.key_length") or (emb / heads if emb and heads else None)
        return {"name": name, "architecture": arch, "context_length": g("context_length"), "template": j.get("template", ""),
                "block_count": g("block_count"), "kv_heads": kv, "head_dim": key_len,
                "capabilities": j.get("capabilities", []), "parameters": j.get("parameters", ""),
                "details": j.get("details", {})}

    async def running(self) -> list[dict]:
        try:
            async with self._client() as c:
                r = await c.get("/api/ps")
                return r.json().get("models", [])
        except Exception:
            return []

    async def chat_once(self, model: str, messages: list[dict], num_ctx: int | None = None, options: dict | None = None, think=None) -> str:
        """Non-agent call (planning / verification): returns the final content only, thinking text excluded."""
        out = ""
        async for chunk in self.chat_stream(model, messages, None, num_ctx, options, think):
            out += chunk.get("message", {}).get("content", "") or ""
        return out

    async def pull_stream(self, model: str) -> AsyncIterator[dict]:
        """Streams /api/pull progress objects: {status, digest?, total?, completed?} or raises OllamaError."""
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=httpx.Timeout(None, connect=10.0)) as c:
                async with c.stream("POST", "/api/pull", json={"model": model, "stream": True}) as r:
                    if r.status_code >= 400:
                        body = (await r.aread()).decode("utf-8", "replace")
                        try:
                            body = json.loads(body).get("error", body)
                        except Exception:
                            pass
                        raise OllamaError(body.strip() or f"HTTP {r.status_code}")
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            obj = json.loads(line)
                        except ValueError:
                            continue
                        if obj.get("error"):
                            raise OllamaError(str(obj["error"]))
                        yield obj
        except OllamaError:
            raise
        except httpx.HTTPError as e:
            raise OllamaError(f"connection to Ollama lost: {str(e) or type(e).__name__}")

    async def delete(self, model: str) -> None:
        """Remove a model from disk (Ollama DELETE /api/delete). Raises OllamaError with Ollama's message on failure."""
        try:
            async with self._client(60.0) as c:
                r = await c.request("DELETE", "/api/delete", json={"model": model})
                if r.status_code >= 400:
                    try:
                        msg = r.json().get("error", r.text)
                    except Exception:
                        msg = r.text
                    raise OllamaError(msg or f"HTTP {r.status_code}")
        except OllamaError:
            raise
        except Exception as e:
            raise OllamaError(f"cannot reach Ollama: {str(e) or type(e).__name__}")

    async def load(self, model: str, num_ctx: int | None = None) -> None:
        """Load the model into memory now (an empty /api/generate request) with the context window the chat will use, so the first prompt does not
        wait for it. Returns when Ollama has it ready; raises OllamaError if it cannot (not installed, out of memory...)."""
        self.used.add(model)
        body: dict = {"model": model, "prompt": "", "stream": False}
        if num_ctx:
            body["options"] = {"num_ctx": num_ctx}
        try:
            async with self._client(900.0) as c:
                r = await c.post("/api/generate", json=body)
                if r.status_code >= 400:
                    try:
                        msg = r.json().get("error", r.text)
                    except Exception:
                        msg = r.text
                    raise OllamaError(msg or f"HTTP {r.status_code}")
        except OllamaError:
            raise
        except Exception as e:
            raise OllamaError(f"cannot reach Ollama: {str(e) or type(e).__name__}")

    async def unload(self, model: str) -> None:
        """Ask Ollama to free the model from memory now (keep_alive=0)."""
        self.used.discard(model)
        try:
            async with self._client(30.0) as c:
                r = await c.post("/api/generate", json={"model": model, "keep_alive": 0})
                if r.status_code >= 400:
                    try:
                        msg = r.json().get("error", r.text)
                    except Exception:
                        msg = r.text
                    raise OllamaError(msg)
        except OllamaError:
            raise
        except Exception as e:
            raise OllamaError(f"cannot reach Ollama: {str(e) or type(e).__name__}")

    async def release(self) -> list[str]:
        """Free, from GPU/VRAM/RAM, every model this app loaded and Ollama still holds. Best effort: Ollama may already be gone. Returns the names freed."""
        freed: list[str] = []
        try:
            held = {m.get("name") or m.get("model") for m in await self.running()}
        except Exception:  # noqa: BLE001
            return freed
        for name in sorted(self.used & held):
            try:
                await self.unload(name)
                freed.append(name)
            except Exception:  # noqa: BLE001
                pass
        self.used.clear()
        return freed

    async def chat_stream(self, model: str, messages: list[dict], tools: list[dict] | None, num_ctx: int | None,
                          options: dict | None = None, think=None) -> AsyncIterator[dict]:
        """`options`: sampling parameters (temperature, top_p, top_k, ...); `think`: True/False/"low"|"medium"|"high" for
        models that report the `thinking` capability (never send it to others: Ollama rejects it)."""
        self.used.add(model)
        body = {"model": model, "messages": messages, "stream": True, "options": {"temperature": 0.2, **(options or {})}}
        if tools:
            body["tools"] = tools
        if num_ctx:
            body["options"]["num_ctx"] = num_ctx
        if think is not None:
            body["think"] = think
        wait = read_timeout()
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=httpx.Timeout(wait, connect=5.0)) as c:
                async for j in self._stream(c, body):
                    yield j
        except httpx.TimeoutException as e:
            raise OllamaError(f"The model did not answer within {int(wait // 60) or 1} minute(s) ({type(e).__name__}). It may be too large or too slow for this prompt on this machine, or still loading: "
                              f"try a smaller model or a smaller context, or raise ZEUS_MODEL_TIMEOUT (seconds) and try again.") from e
        except httpx.ConnectError as e:
            raise OllamaError(f"Ollama is not reachable at {self.base_url} ({e}). Start it and try again.") from e

    async def _stream(self, c, body):
        async with c.stream("POST", "/api/chat", json=body) as r:
            if r.status_code != 200:
                text = (await r.aread()).decode(errors="replace")
                try:
                    text = json.loads(text).get("error", text)
                except Exception:
                    pass
                raise OllamaError(f"Ollama error {r.status_code}: {text}")
            async for line in r.aiter_lines():
                if line.strip():
                    j = json.loads(line)
                    if "error" in j:
                        raise OllamaError(j["error"])
                    yield j
