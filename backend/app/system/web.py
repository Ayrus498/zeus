"""Web addresses for the Browser tool: is an address valid, does it answer, what is the page called, and does it allow being shown inside another app.

A page that sends `X-Frame-Options: DENY|SAMEORIGIN` or a `Content-Security-Policy: frame-ancestors` that does not include everyone cannot be framed;
the tool says so up front instead of showing an empty box. Only the first 64 KB of an HTML page is read (for its title)."""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
from urllib.parse import urlsplit

import httpx

WEB_URL = re.compile(r"^https?://[^\s]+$", re.I)
MAX_URL = 2000
MAX_BYTES = 65536
TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)


def valid_web_url(url: str | None) -> bool:
    """Only http:// and https:// addresses with a host (never javascript:, data:, file: ...)."""
    if not url or len(url) > MAX_URL or not WEB_URL.match(url):
        return False
    try:
        return bool(urlsplit(url).hostname)
    except ValueError:
        return False


def frame_block(headers: httpx.Headers) -> str | None:
    """Why the page refuses to be framed (the header and its value), or None when it allows it."""
    xfo = (headers.get("x-frame-options") or "").strip()
    if xfo:
        return f"X-Frame-Options: {xfo}"                                   # DENY, SAMEORIGIN, and the obsolete ALLOW-FROM all keep us out
    for csp in headers.get_list("content-security-policy"):
        for directive in csp.split(";"):
            parts = directive.strip().split()
            if parts and parts[0].lower() == "frame-ancestors":
                allowed = [p.lower() for p in parts[1:]]
                if "*" in allowed or "http:" in allowed or "https:" in allowed:
                    continue
                return f"Content-Security-Policy: frame-ancestors {' '.join(parts[1:]) or "'none'"}"
    return None


def page_title(body: bytes) -> str | None:
    m = TITLE.search(body.decode("utf-8", errors="replace"))
    t = " ".join(html.unescape(m.group(1)).split()) if m else ""
    return t[:120] or None


def _where(url: str) -> str:
    p = urlsplit(url)
    return f"{p.hostname}:{p.port}" if p.port else (p.hostname or url)


async def probe(url: str) -> dict:
    """{"ok": True, url, final_url, status, title, content_type, frameable, blocked_by} when something answers, else {"ok": False, kind, error}.
    Never raises: the Browser tool shows the message."""
    if not valid_web_url(url):
        return {"ok": False, "kind": "invalid", "error": "Only http:// and https:// addresses can be opened."}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0), follow_redirects=True, max_redirects=5, headers={"User-Agent": "zeus-agent"}) as c:
            async with c.stream("GET", url, headers={"Accept": "text/html,*/*;q=0.8"}) as r:
                ctype = r.headers.get("content-type", "")
                body = b""
                if "html" in ctype.lower():
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) >= MAX_BYTES:
                            break
                block = frame_block(r.headers)
                return {"ok": True, "url": url, "final_url": str(r.url), "status": r.status_code, "title": page_title(body), "content_type": ctype.split(";")[0].strip() or None,
                        "frameable": block is None, "blocked_by": block}
    except httpx.ConnectTimeout:
        return {"ok": False, "kind": "timeout", "error": f"{_where(url)} did not answer in time."}
    except httpx.TimeoutException:
        return {"ok": False, "kind": "timeout", "error": f"{_where(url)} took too long to respond."}
    except httpx.ConnectError as e:
        dns = any(w in str(e).lower() for w in ("name or service", "nodename", "getaddrinfo", "temporary failure in name", "no address"))
        return {"ok": False, "kind": "dns" if dns else "unreachable",
                "error": f"Could not find the host {_where(url)}." if dns else f"Nothing answered at {_where(url)}. If it is a development server, start it first."}
    except httpx.TooManyRedirects:
        return {"ok": False, "kind": "redirects", "error": f"{_where(url)} redirected too many times."}
    except httpx.HTTPError as e:
        return {"ok": False, "kind": "error", "error": f"Could not load {_where(url)}: {str(e) or type(e).__name__}."}


def open_in_browser(url: str) -> None:
    """Open an http(s) address in the user's default browser. Raises ValueError (not a web address) or RuntimeError (no opener installed)."""
    if not valid_web_url(url):
        raise ValueError("only http:// and https:// addresses can be opened")
    opener = shutil.which("xdg-open") or shutil.which("gio")
    if not opener:
        raise RuntimeError("no browser opener found (install xdg-utils)")
    cmd = [opener, url] if os.path.basename(opener) == "xdg-open" else [opener, "open", url]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
