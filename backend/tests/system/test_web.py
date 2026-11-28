"""The Browser tool's look at an address: valid or not, does it answer, its title, and whether it allows being shown inside another app."""
import httpx
import pytest

from app.system import web

REAL_CLIENT = httpx.AsyncClient


def serve(monkeypatch, handler):
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler), **kw))


def page(headers=None, body="<html><head><title> My  App </title></head></html>", status=200, ctype="text/html; charset=utf-8"):
    return lambda req: httpx.Response(status, headers={"content-type": ctype, **(headers or {})}, content=body.encode())


@pytest.mark.parametrize("url", ["http://localhost:3000", "https://example.com/a?b=c#d", "http://127.0.0.1:8000/x", "HTTP://EXAMPLE.COM"])
def test_web_addresses_are_accepted(url):
    assert web.valid_web_url(url)


@pytest.mark.parametrize("url", ["", None, "javascript:alert(1)", "data:text/html,hi", "file:///etc/passwd", "ftp://x.org", "http://", "https:///path", "http://a b.com", "example.com", "http://x.org/" + "a" * 2100])
def test_everything_else_is_refused(url):
    assert not web.valid_web_url(url)


async def test_a_page_that_allows_framing_gives_its_title(monkeypatch):
    serve(monkeypatch, page())
    r = await web.probe("http://localhost:3000/")
    assert r["ok"] and r["frameable"] is True and r["blocked_by"] is None and r["status"] == 200
    assert r["title"] == "My App" and r["content_type"] == "text/html" and r["final_url"] == "http://localhost:3000/"


@pytest.mark.parametrize("headers,why", [
    ({"X-Frame-Options": "DENY"}, "X-Frame-Options: DENY"),
    ({"X-Frame-Options": "SAMEORIGIN"}, "X-Frame-Options: SAMEORIGIN"),
    ({"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'"}, "frame-ancestors 'none'"),
    ({"Content-Security-Policy": "frame-ancestors 'self' https://partner.example"}, "frame-ancestors 'self' https://partner.example"),
])
async def test_a_page_that_refuses_framing_says_which_header(monkeypatch, headers, why):
    serve(monkeypatch, page(headers))
    r = await web.probe("https://example.com/")
    assert r["ok"] and r["frameable"] is False and why in r["blocked_by"]


@pytest.mark.parametrize("csp", ["frame-ancestors *", "frame-ancestors https:", "default-src 'self'", "frame-ancestors http: https:"])
async def test_a_policy_that_lets_everyone_in_is_not_a_block(monkeypatch, csp):
    serve(monkeypatch, page({"Content-Security-Policy": csp}))
    assert (await web.probe("https://example.com/"))["frameable"] is True


async def test_an_api_answer_is_reported_without_reading_a_title(monkeypatch):
    serve(monkeypatch, page(body='{"ok": true, "title": "<title>no</title>"}', ctype="application/json"))
    r = await web.probe("http://localhost:8000/api")
    assert r["ok"] and r["title"] is None and r["content_type"] == "application/json" and r["frameable"] is True


async def test_an_error_page_still_counts_as_an_answer_with_its_status(monkeypatch):
    serve(monkeypatch, page(status=404, body="<title>Not found</title>"))
    r = await web.probe("http://localhost:3000/nope")
    assert r["ok"] and r["status"] == 404 and r["title"] == "Not found"


async def test_redirects_are_followed_and_the_final_address_is_reported(monkeypatch):
    def handler(req):
        if req.url.path == "/old":
            return httpx.Response(302, headers={"location": "http://localhost:3000/new"})
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<title>New</title>")
    serve(monkeypatch, handler)
    r = await web.probe("http://localhost:3000/old")
    assert r["final_url"] == "http://localhost:3000/new" and r["title"] == "New"


async def test_a_long_page_is_only_read_as_far_as_needed(monkeypatch):
    serve(monkeypatch, page(body="<title>Big</title>" + "x" * 500_000))
    assert (await web.probe("http://localhost:3000/"))["title"] == "Big"


@pytest.mark.parametrize("exc,kind,text", [
    (httpx.ConnectError("[Errno 111] Connection refused"), "unreachable", "Nothing answered at localhost:3000"),
    (httpx.ConnectError("[Errno -2] Name or service not known"), "dns", "Could not find the host localhost:3000"),
    (httpx.ConnectTimeout("slow"), "timeout", "did not answer in time"),
    (httpx.ReadTimeout("slow"), "timeout", "took too long"),
    (httpx.TooManyRedirects("loop"), "redirects", "redirected too many times"),
])
async def test_a_failure_becomes_a_message_not_an_exception(monkeypatch, exc, kind, text):
    def boom(req):
        raise exc
    serve(monkeypatch, boom)
    r = await web.probe("http://localhost:3000/")
    assert r["ok"] is False and r["kind"] == kind and text in r["error"]


async def test_an_invalid_address_is_refused_before_anything_is_fetched(monkeypatch):
    serve(monkeypatch, lambda req: pytest.fail("must not be fetched"))
    r = await web.probe("file:///etc/passwd")
    assert r == {"ok": False, "kind": "invalid", "error": "Only http:// and https:// addresses can be opened."}


def test_open_in_browser_starts_the_opener_detached_and_only_for_web_addresses(monkeypatch):
    calls = []
    monkeypatch.setattr(web.shutil, "which", lambda n: "/usr/bin/xdg-open" if n == "xdg-open" else None)
    monkeypatch.setattr(web.subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    web.open_in_browser("https://example.com/x")
    assert calls[0][0] == ["/usr/bin/xdg-open", "https://example.com/x"] and calls[0][1]["start_new_session"] is True
    with pytest.raises(ValueError):
        web.open_in_browser("javascript:alert(1)")
    monkeypatch.setattr(web.shutil, "which", lambda n: None)
    with pytest.raises(RuntimeError, match="xdg-utils"):
        web.open_in_browser("https://example.com")
