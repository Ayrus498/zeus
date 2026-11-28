"""Loading a model before it is needed, one at a time, with a state the UI can show.

Choosing a model (or another context size) should not leave the first prompt to wait for the load, and the model that was loaded before
should leave the GPU/CPU first. `ModelLoader.load` does both in that order and keeps `state` ({phase: idle|unloading|loading|ready|error, ...}) so a
page can poll it while its request is open. Loads are serialised: a second request waits for the first, then unloads what the first loaded."""
from __future__ import annotations

import asyncio
import time

from .base import ConnectorError


def name_of(m: dict) -> str:
    return m.get("name") or m.get("model") or ""


class ModelLoader:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.state: dict = {"phase": "idle"}

    def snapshot(self) -> dict:
        return dict(self.state)

    async def load(self, prov, model: str, num_ctx: int | None, keep_others: bool = False) -> dict:
        """Unload the other models (unless `keep_others`: a conversation may be mid-answer on one), then load `model`.
        Returns {"unloaded": [...], "running": <the engine's entry for the model or None>, "seconds": float}. Raises ConnectorError."""
        async with self._lock:
            started = time.monotonic()
            self.state = {"phase": "unloading", "model": model, "unloading": [], "since": time.time()}
            unloaded: list[str] = []
            try:
                if not keep_others:
                    others = [name_of(m) for m in await prov.running() if name_of(m) and name_of(m) != model]
                    self.state["unloading"] = others
                    for n in others:
                        await prov.unload(n)
                        unloaded.append(n)
                self.state = {"phase": "loading", "model": model, "unloaded": unloaded, "since": time.time()}
                await prov.load(model, num_ctx)
                entry = next((m for m in await prov.running() if name_of(m) == model), None)
            except ConnectorError as e:
                self.state = {"phase": "error", "model": model, "error": str(e)}
                raise
            except Exception as e:                                          # an engine bug must not leave the state stuck on "loading"
                self.state = {"phase": "error", "model": model, "error": str(e) or type(e).__name__}
                raise ConnectorError(self.state["error"])
            seconds = round(time.monotonic() - started, 1)
            self.state = {"phase": "ready", "model": model, "unloaded": unloaded, "seconds": seconds}
            return {"unloaded": unloaded, "running": entry, "seconds": seconds}
