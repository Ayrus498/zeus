"""Checks shared by the API routes."""
from __future__ import annotations

import re

from fastapi import HTTPException, Request

LOCAL_ORIGIN = re.compile(r"^(?:tauri://localhost|https?://(?:tauri\.localhost|localhost|127\.0\.0\.1|\[::1\])(?::\d+)?)$")
LOCAL_HOST = re.compile(r"^(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$")


def require_local_caller(request: Request) -> None:
    """A web page on the internet must never be able to trigger a reset (or make this computer fetch addresses) through the browser: the request has to come
    from the app itself (its own origins), a local script, or the terminal app (no Origin header), addressed to this machine (Host check against DNS rebinding)."""
    origin, host = request.headers.get("origin"), request.headers.get("host", "")
    if (origin is not None and not LOCAL_ORIGIN.match(origin)) or not LOCAL_HOST.match(host):
        raise HTTPException(403, "this action is only available from the Zeus-Agent app on this computer")
