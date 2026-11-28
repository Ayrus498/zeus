"""Models: the installed ones, a model's details, loading one into memory before it is needed, and what is in memory right now."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ...modelconnectors.base import ConnectorError
from ...system.hardware import context_warning
from ...system.metrics import describe_ps
from ..schemas import ModelLoadReq


def router(ctx) -> APIRouter:
    r = APIRouter()
    provider = ctx.provider

    @r.get("/api/models")
    async def models():
        """The models installed in Ollama."""
        try:
            return await provider().list_models()
        except ConnectorError as e:
            raise HTTPException(503, str(e))

    @r.post("/api/models/load")
    async def load_model(b: ModelLoadReq):
        """Load a model into memory now, after unloading the others, and return when it is ready (poll /api/models/load-state for the phase).
        Other models stay loaded while a conversation is mid-answer: it may be using one."""
        prov = provider()
        model = (b.model or "").strip()
        if not model or model == "auto":
            raise HTTPException(400, "choose a model to load (Auto mode picks one per prompt)")
        try:
            if model not in {m["name"] for m in await prov.list_models()}:
                raise HTTPException(404, f"model '{model}' is not installed")
            busy = any(rt.running for rt in ctx.runtimes.values())
            res = await ctx.loader.load(prov, model, b.num_ctx, keep_others=busy)
        except ConnectorError as e:
            raise HTTPException(502, str(e))
        info = describe_ps([res["running"]])[0] if res["running"] else None
        return {"ok": True, "model": model, "unloaded": res["unloaded"], "seconds": res["seconds"], "processor": info["processor"] if info else None,
                "size": info["size"] if info else None, "kept_others": busy}

    @r.get("/api/models/loaded")
    async def loaded_models():
        """What Ollama has in memory right now (name, size, context window and where it runs: GPU/CPU), for the status under the model dropdown."""
        try:
            rows = describe_ps(await provider().running())
        except ConnectorError:
            rows = []
        return {"models": rows}

    @r.get("/api/models/load-state")
    async def load_state():
        return ctx.loader.snapshot()

    @r.get("/api/models/info")
    async def model_info(name: str, num_ctx: int | None = None):
        prov = provider()
        try:
            meta = await prov.show(name)
            size = next((m["size"] for m in await prov.list_models() if m["name"] == name), 0)
        except ConnectorError as e:
            raise HTTPException(404 if ("not installed" in str(e) or "not found" in str(e)) else 503, str(e))
        meta["size"] = size
        meta["tools_supported"] = ("tools" in meta["capabilities"]) if meta["capabilities"] else None
        if num_ctx:
            meta["context_check"] = context_warning(meta, size, num_ctx)
        return meta

    return r
