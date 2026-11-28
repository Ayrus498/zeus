"""The Browser tool: look at a web address before it is shown in the right pane, and open one in the system browser when it cannot be shown."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from ...system import web
from ..guards import require_local_caller
from ..schemas import UrlReq


def router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/browser/probe")
    async def probe(url: str, request: Request):
        """Does the address answer, what is the page called and does it allow being framed. Only the app itself may ask (this computer fetches the address)."""
        require_local_caller(request)
        return await web.probe(url)

    @r.post("/api/browser/open-external")
    async def open_external(b: UrlReq, request: Request):
        """Open any http(s) address in the user's own browser (the pages that cannot be shown in the tool)."""
        require_local_caller(request)
        try:
            web.open_in_browser(b.url)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except RuntimeError as e:
            raise HTTPException(501, str(e))
        return {"ok": True}

    return r
