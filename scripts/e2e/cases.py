"""The end-to-end cases. GUI cases drive the real built UI in Chromium; CLI cases drive the real terminal app through a pseudo-terminal.
They run in order and share one stack, so the last cases prove that the desktop app and the terminal app hand a conversation to each other."""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from framework import Skip, case, expect
from harness import BACKEND, backend_python, free_port, http, strip_ansi
from terminal import Term

def model_btn(page):
    return page.get_by_role("button", name="Model").first


def orch_project(st, name: str) -> dict:
    """An Orchestrator project: made inside the Orchestrator's workspace folder (chosen on first use), apart from the normal projects."""
    ws = st.tmp / "orch-workspace"
    ws.mkdir(exist_ok=True)
    http("PUT", f"{st.api}/api/orchestrator/workspace", {"path": str(ws)})
    return http("POST", f"{st.api}/api/orchestrator/projects", {"name": name})["project"]


def drag_card(page, n: int, column: str):
    """Drag a board card by its title (the buttons on a card are not draggable) onto a column."""
    a, z = page.get_by_test_id(f"orch-card-{n}").bounding_box(), page.get_by_test_id(f"orch-col-{column}").bounding_box()
    page.mouse.move(a["x"] + a["width"] / 2, a["y"] + 12)
    page.mouse.down()
    page.mouse.move(a["x"] + a["width"] / 2 + 10, a["y"] + 20, steps=3)
    page.mouse.move(z["x"] + z["width"] / 2, z["y"] + 80, steps=12)
    page.mouse.up()


def pick(page, aria: str, option: str):
    page.get_by_role("button", name=aria).first.click()
    page.get_by_role("option", name=re.compile(option)).first.click()
    page.wait_for_timeout(500)


def send(page, text: str):
    box = page.locator("textarea").first
    box.fill(text)
    box.press("Enter")


# ------------------------------------------------------------------ GUI
def new_chat(pg):
    """The sidebar's + New chat: the settings dialog first, then the conversation."""
    pg.get_by_test_id("sidebar-new-chat").click()
    pg.wait_for_selector("[data-testid=chat-setup]", timeout=20000)
    pg.get_by_test_id("chat-setup-start").click()
    pg.wait_for_selector("[data-testid=chat-setup]", state="detached", timeout=20000)
    pg.wait_for_timeout(500)


def enter(pg, ui):
    """Load the app and go past the start page into the most recent project (what opening the app used to do by itself)."""
    pg.goto(ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("recent-project").filter(has_text="/proj").first.click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)


@case("gui", "Start page: + New chat, Open folder, New project and the recent projects; nothing opens by itself")
def gui_start_page(c):
    pg, st = c.page, c.stack
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    expect(pg.get_by_test_id("model-load-status").count() == 0, "the chat must not open before you choose")
    for t in ("welcome-new-chat", "welcome-open-folder", "welcome-new-project"):
        expect(pg.get_by_test_id(t).is_visible(), f"{t} is missing from the start page")
    expect("+ New chat" in pg.get_by_test_id("welcome-new-chat").inner_text(), "the first action should read '+ New chat'")
    pg.get_by_test_id("recent-project").first.wait_for(timeout=30000)               # the list appears once the backend has answered
    recent = pg.get_by_test_id("recent-project")
    expect(recent.count() == 1 and "proj" in recent.first.inner_text(), f"the recent projects list is wrong: {recent.all_inner_texts()}")
    expect(http("GET", f"{st.api}/api/sessions") == [], "the start page must not create a conversation")
    for t in ("welcome-new-chat", "welcome-open-folder", "welcome-new-project"):
        box = pg.get_by_test_id(t).bounding_box()
        expect(box and abs(box["width"] - box["height"]) < 2 and 100 <= box["width"] <= 200, f"{t} should be a compact square tile: {box}")
        expect(pg.get_by_test_id(t).locator("svg").count() == 1, f"{t} should show its icon")
    pg.get_by_test_id("welcome-new-chat").click()
    pg.wait_for_selector("[data-testid=chat-setup]", timeout=20000)               # the model settings come first
    expect(pg.get_by_test_id("no-ollama-notice").count() == 0, "the setup notice must not show while Ollama is available")
    expect(http("GET", f"{st.api}/api/sessions") == [], "nothing is created until the settings are confirmed")
    pick(pg, "Chat model", "fake-coder")
    pick(pg, "Chat context", "16K")
    pg.get_by_test_id("chat-setup-start").click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    made = http("GET", f"{st.api}/api/sessions")
    expect(len(made) == 1 and made[0]["model"] == "fake-coder:1b" and made[0]["num_ctx"] == 16384, f"+ New chat should start one conversation with the chosen settings: {made}")
    listed = http("GET", f"{st.api}/api/projects")
    expect(all(x["id"] != made[0]["project_id"] for x in listed), f"a chat with no folder must not show up as a project: {listed}")
    expect("fake-coder" in model_btn(pg).inner_text(), "the chat window shows the chosen model")
    pick(pg, "Context window", "32K")                                             # and the same settings stay editable in the chat window
    expect(http("GET", f"{st.api}/api/sessions")[0]["num_ctx"] == 32768, "the context window can still be changed in the chat window")
    pg.get_by_test_id("go-welcome").click()
    pg.wait_for_selector("[data-testid=welcome]")
    pg.get_by_test_id("welcome-start-new").click()                                 # cancelling the settings creates nothing
    pg.wait_for_selector("[data-testid=chat-setup]")
    pg.get_by_role("button", name="Cancel").click()
    pg.wait_for_selector("[data-testid=welcome]")
    expect(len(http("GET", f"{st.api}/api/sessions")) == 1, "Cancel must not create a conversation")
    pg.get_by_test_id("recent-project").filter(has_text="/proj").first.click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    expect(len(http("GET", f"{st.api}/api/sessions")) == 1, "opening a recent project must not add a conversation")


@case("gui", "Start page resumes the last conversation; a conversation with no folder is a chat, one in a folder is a session")
def gui_resume_and_wording(c):
    pg, st = c.page, c.stack
    state_sid = lambda: (http("GET", f"{st.api}/api/state").get("state") or {}).get("session", {}).get("id")      # noqa: E731
    if pg.get_by_test_id("welcome").count() == 0:
        pg.get_by_test_id("go-welcome").click()
    pg.wait_for_selector("[data-testid=welcome]")

    # a chat without a folder: "chat" everywhere
    pg.get_by_test_id("welcome-start-new").click()
    pg.wait_for_selector("[data-testid=chat-setup]", timeout=20000)
    expect("New chat" in pg.get_by_test_id("chat-setup").locator("xpath=ancestor::*[@role='dialog']").inner_text(), "the dialog of a no-folder conversation is a chat")
    expect("Start chat" in pg.get_by_test_id("chat-setup-start").inner_text(), "the button should read Start chat")
    pg.get_by_test_id("chat-setup-start").click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    pg.wait_for_timeout(500)
    chat_id = state_sid()
    side = pg.locator("aside")
    expect("recent chats" in side.inner_text().lower() and "New chat" in pg.get_by_test_id("sidebar-new-chat").inner_text(), f"no folder: the sidebar speaks of chats: {side.inner_text()[:300]}")
    expect("New chat" in side.inner_text(), "an unnamed chat is shown as 'New chat', not 'New session'")

    # back on the start page the first tile picks up where we left off
    pg.get_by_test_id("go-welcome").click()
    pg.get_by_test_id("welcome-resume").wait_for(timeout=20000)
    tile = pg.get_by_test_id("welcome-resume")
    expect("Resume chat" in tile.inner_text() and "New chat" in tile.inner_text(), f"the tile should offer to resume the chat: {tile.inner_text()}")
    expect(pg.get_by_test_id("welcome-new-chat").count() == 0 and pg.get_by_test_id("welcome-start-new").count() == 1, "with history the new chat moves to a link in Recent")
    expect(pg.get_by_test_id("recent-chat").count() >= 1, "the chats without a folder are listed under Recent")
    tile.click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    pg.wait_for_timeout(500)
    expect(state_sid() == chat_id, f"Resume should reopen the conversation that was open last ({chat_id}), not another: {state_sid()}")

    # a session in a folder: "session" everywhere
    pg.get_by_test_id("go-welcome").click()
    pg.get_by_test_id("recent-project").filter(has_text="/proj").first.click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    pg.get_by_test_id("sidebar-new-chat").click()
    pg.wait_for_selector("[data-testid=chat-setup]", timeout=20000)
    dlg = pg.get_by_test_id("chat-setup").locator("xpath=ancestor::*[@role='dialog']").inner_text()
    expect("New session" in dlg and "Start session" in pg.get_by_test_id("chat-setup-start").inner_text(), f"in a folder it is a session: {dlg[:200]}")
    pg.get_by_test_id("chat-setup-start").click()
    pg.wait_for_selector("[data-testid=chat-setup]", state="detached", timeout=20000)
    pg.wait_for_timeout(500)
    session_id = state_sid()
    expect(session_id != chat_id, "a new session was made in the folder")
    side = pg.locator("aside").inner_text()
    expect("recent sessions" in side.lower() and "New session" in pg.get_by_test_id("sidebar-new-chat").inner_text(), f"in a folder the sidebar speaks of sessions: {side[:300]}")
    expect(pg.get_by_role("button", name="Delete session").count() >= 1 or pg.locator("[aria-label='Delete session']").count() >= 1, "the delete button says session")

    pg.get_by_test_id("go-welcome").click()
    pg.get_by_test_id("welcome-resume").wait_for(timeout=20000)
    tile = pg.get_by_test_id("welcome-resume")
    expect("Resume session" in tile.inner_text() and "proj" in tile.inner_text(), f"the tile should offer the session and its folder: {tile.inner_text()}")
    tile.click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    pg.wait_for_timeout(500)
    expect(state_sid() == session_id, f"Resume should reopen the session in the folder ({session_id}): {state_sid()}")


@case("gui", "New chat while Ollama is not running points to zeus-agent.web.app for the setup steps")
def gui_new_chat_without_ollama(c):
    import json
    pg = c.page
    if pg.get_by_test_id("welcome").count() == 0:
        pg.get_by_test_id("go-welcome").click()
        pg.wait_for_selector("[data-testid=welcome]")

    def ollama_down(route):                                                         # the same answer as a computer where Ollama is not running
        r = route.fetch()
        doc = r.json()
        doc.update({"connected": False, "error": "connection refused"})
        route.fulfill(response=r, body=json.dumps(doc), content_type="application/json")
    pg.route("**/api/ollama/status", ollama_down)
    try:
        pg.get_by_test_id("welcome-start-new").click()
        pg.get_by_test_id("no-ollama-notice").wait_for(timeout=20000)
        note = pg.get_by_test_id("no-ollama-notice")
        link = note.locator("a")
        expect(link.count() == 1 and link.get_attribute("href") == "https://zeus-agent.web.app/", f"the notice should link to the setup steps: {note.inner_text()}")
        expect("Ollama is not available" in note.inner_text() and "llama.cpp" not in note.inner_text(), "the notice should say what is missing")
        expect(pg.get_by_test_id("chat-setup-start").is_enabled(), "the chat can still be started: the model can be chosen later")
    finally:
        pg.unroute("**/api/ollama/status")
        pg.get_by_role("button", name="Cancel").click()
    pg.wait_for_selector("[data-testid=welcome]")
    pg.get_by_test_id("welcome-start-new").click()
    pg.wait_for_selector("[data-testid=chat-setup]")
    try:                                                                            # opening the dialog re-reads Ollama's status: the notice leaves once that answer is in
        pg.get_by_test_id("no-ollama-notice").wait_for(state="detached", timeout=10000)
    except Exception:
        pass
    expect(pg.get_by_test_id("no-ollama-notice").count() == 0, "the notice goes away when Ollama is available again")
    pg.get_by_role("button", name="Cancel").click()
    pg.wait_for_selector("[data-testid=welcome]")


@case("gui", "Choosing a model unloads the previous one, shows the load progress under the dropdown, and Enter waits until the model is loaded")
def gui_model_load_progress(c):
    pg, st = c.page, c.stack
    ps = lambda: sorted(m["name"] for m in http("GET", f"http://127.0.0.1:{st.ollama_port}/api/ps")["models"])     # noqa: E731
    if pg.get_by_test_id("model-load-status").count() == 0:
        if pg.get_by_test_id("welcome").count() == 0:
            pg.get_by_test_id("go-welcome").click()
        pg.get_by_test_id("recent-project").first.click()
        pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    status = pg.get_by_test_id("model-load-status")
    pick(pg, "Model", "fake-coder")
    pg.locator("[data-testid=model-load-status][data-phase=ready]").wait_for(timeout=15000)
    expect(ps() == ["fake-coder:1b"], f"the chosen model should be loaded: {ps()}")
    txt = status.inner_text()
    expect("fake-coder:1b" in txt and "loaded" in txt and "100% GPU" in txt, f"the stats should name the model and say where it runs: {txt}")
    sb, mdl = status.bounding_box(), model_btn(pg).bounding_box()
    expect(sb["y"] >= mdl["y"] + mdl["height"] - 1 and abs(sb["x"] - mdl["x"]) <= 40, f"the stats belong right below the model dropdown: model {mdl}, status {sb}")

    pick(pg, "Model", "fake-slow")                                                 # slow to load (2 s in the fake)
    loading = pg.locator("[data-testid=model-load-status][data-phase=loading], [data-testid=model-load-status][data-phase=unloading]")
    loading.first.wait_for(timeout=5000)
    expect("fake-slow:1b" in status.inner_text() and "not ready" in status.inner_text() or "Unloading" in status.inner_text(), f"the progress should name the model: {status.inner_text()}")
    expect(pg.locator(".zeus-indeterminate").count() == 1, "a progress bar should show while loading")
    sid = http("GET", f"{st.api}/api/sessions")[0]["id"]
    before = len(http("GET", f"{st.api}/api/sessions/{sid}/messages"))
    pg.locator("textarea").first.fill("hello while loading")                         # typing is allowed...
    pg.locator("textarea").first.press("Enter")                                      # ...Enter waits for the model
    pg.get_by_test_id("queued-chip").wait_for(timeout=3000)
    expect(len(http("GET", f"{st.api}/api/sessions/{sid}/messages")) == before, "the prompt must not be sent while the model is loading")
    pg.locator("[data-testid=model-load-status][data-phase=ready]").wait_for(timeout=20000)
    pg.get_by_test_id("queued-chip").wait_for(state="detached", timeout=10000)
    pg.wait_for_function("() => document.body.innerText.includes('Hello from fake ollama')", timeout=20000)         # the queued prompt was sent and answered
    expect(ps() == ["fake-slow:1b"], f"the previous model should have been unloaded: {ps()}")
    expect(len(http("GET", f"{st.api}/api/sessions/{sid}/messages")) > before, "the queued prompt should have been sent once the model was ready")

    pick(pg, "Model", "fake-coder")                                                  # leave the conversation as the other cases expect it
    pg.locator("[data-testid=model-load-status][data-phase=ready]").wait_for(timeout=15000)
    expect(ps() == ["fake-coder:1b"], f"switching back should unload the slow model: {ps()}")
    expect("Loaded in" in status.inner_text(), f"after a real load the stats say how long it took: {status.inner_text()}")

    pg.reload()                                                                      # the stats do not disappear: they are read from what is in memory
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("recent-project").first.click()
    pg.locator("[data-testid=model-load-status][data-phase=ready]").wait_for(timeout=15000)
    txt = status.inner_text()
    expect("fake-coder:1b" in txt and "100% GPU" in txt and "Size" in txt and "Context" in txt, f"the loaded model's stats should still be shown after a reload: {txt}")
    http("POST", f"http://127.0.0.1:{st.ollama_port}/api/generate", {"model": "fake-coder:1b", "keep_alive": 0})          # the engine frees it (Ollama does this after a few idle minutes)
    pg.locator("[data-testid=model-load-status][data-phase=idle]").wait_for(timeout=25000)
    expect("not loaded" in status.inner_text() and pg.get_by_test_id("model-load-now").count() == 1, f"an unloaded model should say so and offer Load now: {status.inner_text()}")
    pg.get_by_test_id("model-load-now").click()
    pg.locator("[data-testid=model-load-status][data-phase=ready]").wait_for(timeout=15000)
    expect(ps() == ["fake-coder:1b"], f"Load now should load the model again: {ps()}")


class _Pages(BaseHTTPRequestHandler):
    """A tiny web service for the Browser tool: /page can be framed, /denied sends X-Frame-Options: DENY, /api answers JSON."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        body, ctype, extra = b"<html><head><title>E2E Page</title></head><body><h1>hello from the browser tool</h1></body></html>", "text/html", {}
        if self.path.startswith("/denied"):
            body, extra = b"<html><head><title>Denied</title></head><body>private</body></html>", {"X-Frame-Options": "DENY"}
        elif self.path.startswith("/api"):
            body, ctype = b'{"service": "up"}', "application/json"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        for k, v in extra.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@case("gui", "Links open in the Browser tool on the right: from the chat and from command output, with the address bar, back, and pages that refuse to be shown")
def gui_browser_tool(c):
    pg, st = c.page, c.stack
    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), _Pages)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        if pg.get_by_test_id("model-load-status").count() == 0:
            if pg.get_by_test_id("welcome").count() == 0:
                pg.get_by_test_id("go-welcome").click()
            pg.get_by_test_id("recent-project").first.click()
            pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
        pg.get_by_role("button", name="Browser", exact=True).first.click()                    # the tab exists and starts empty
        pg.get_by_test_id("browser-empty").wait_for(timeout=5000)

        send(pg, f"LINK {base}/page")                                                          # a link in a chat answer...
        pg.get_by_test_id("web-link").first.wait_for(timeout=30000)
        pg.get_by_role("button", name="Files", exact=True).first.click()                       # (the tool is not what is showing now)
        pg.get_by_test_id("web-link").first.click()                                            # ...opens the tool, on the right
        pg.get_by_test_id("browser-frame").wait_for(timeout=15000)
        page = pg.frame_locator("[data-testid=browser-frame]")
        page.get_by_text("hello from the browser tool").wait_for(timeout=10000)
        tool, box = pg.get_by_test_id("browser-tool").bounding_box(), pg.locator("textarea").first.bounding_box()
        expect(tool["x"] >= box["x"] + box["width"] - 2, f"the tool should open on the right of the chat: tool {tool}, prompt {box}")
        pg.get_by_test_id("browser-title").wait_for(timeout=10000)
        expect("E2E Page" in pg.get_by_test_id("browser-title").inner_text(), "the tool should show the page's title")

        addr = pg.get_by_test_id("browser-address")                                            # the address bar takes a bare host:port
        addr.fill(f"127.0.0.1:{port}/api")
        addr.press("Enter")
        pg.wait_for_function("() => document.querySelector('[data-testid=browser-address]').value.includes('/api')")
        pg.get_by_test_id("browser-frame").wait_for(timeout=10000)
        expect(addr.input_value() == f"{base}/api", f"the address should be completed to a full address: {addr.input_value()}")

        addr.fill(f"{base}/denied")                                                            # a page that refuses to be framed says so, and why
        addr.press("Enter")
        pg.get_by_test_id("browser-blocked").wait_for(timeout=10000)
        expect("X-Frame-Options" in pg.get_by_test_id("browser-blocked").inner_text() and pg.get_by_test_id("browser-open-external").count() == 1, "the blocked page should name the header and offer your own browser")
        expect(pg.get_by_test_id("browser-frame").count() == 0, "a page that refuses framing must not be framed unless asked")
        pg.get_by_test_id("browser-show-anyway").click()
        pg.get_by_test_id("browser-frame").wait_for(timeout=5000)

        addr.fill("127.0.0.1:1")                                                               # nothing listens there
        addr.press("Enter")
        pg.get_by_test_id("browser-error").wait_for(timeout=15000)
        expect("Nothing answered" in pg.get_by_test_id("browser-error").inner_text(), f"an address nobody answers at should say so: {pg.get_by_test_id('browser-error').inner_text()}")
        addr.fill("javascript:alert(1)")
        addr.press("Enter")
        pg.get_by_test_id("browser-error").wait_for(timeout=5000)
        expect("not a web address" in pg.get_by_test_id("browser-error").inner_text(), "javascript: must be refused")

        pg.get_by_role("button", name="Back").click()                                          # back goes through the addresses opened in the tool, newest first
        pg.get_by_test_id("browser-blocked").wait_for(timeout=15000)                           # /denied (the unreachable address and javascript: before it are behind us)
        pg.get_by_role("button", name="Back").click()
        pg.get_by_test_id("browser-frame").wait_for(timeout=15000)
        expect(addr.input_value() == f"{base}/api", f"going back should return to the service: {addr.input_value()}")
        pg.get_by_role("button", name="Back").click()
        pg.wait_for_function("() => document.querySelector('[data-testid=browser-address]').value.endsWith('/page')")
        pg.get_by_test_id("browser-frame").wait_for(timeout=15000)
        pg.frame_locator("[data-testid=browser-frame]").get_by_text("hello from the browser tool").wait_for(timeout=10000)
        expect(pg.get_by_role("button", name="Back").is_disabled(), "the first page has nothing behind it")
        pg.get_by_role("button", name="Forward").click()
        pg.wait_for_function("() => document.querySelector('[data-testid=browser-address]').value.endsWith('/api')")

        pg.get_by_role("button", name="Terminal", exact=True).first.click()                    # an address in command output is a link too
        cmd = pg.get_by_label("Terminal command")
        cmd.fill(f"echo serving at {base}/api")
        cmd.press("Enter")
        pg.locator("[aria-label='Terminal output'] [data-testid=web-link]").first.wait_for(timeout=15000)
        pg.locator("[aria-label='Terminal output'] [data-testid=web-link]").first.click()
        pg.get_by_test_id("browser-frame").wait_for(timeout=15000)
        expect(addr.input_value() == f"{base}/api", f"the link in the terminal output should open in the tool: {addr.input_value()}")
    finally:
        srv.shutdown()


@case("gui", "Token usage window: a window of its own with tokens, latency and processing time per response, any conversation selectable, live and light on the backend")
def gui_usage_window(c):
    pg, st = c.page, c.stack
    if pg.get_by_test_id("model-load-status").count() == 0:
        if pg.get_by_test_id("welcome").count() == 0:
            pg.get_by_test_id("go-welcome").click()
        pg.get_by_test_id("recent-project").first.click()
        pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    pg.get_by_role("button", name="Files", exact=True).first.click()
    send(pg, "Say hi for the usage window")
    pg.get_by_text("Hello from fake ollama").last.wait_for(timeout=30000)
    pg.wait_for_function("() => document.querySelector('[data-testid=open-usage]').innerText.match(/In\\/Out: [1-9]/)", timeout=15000)       # the status bar counts the tokens

    with pg.context.expect_page() as opened:                                                  # the button opens a window of its own...
        pg.get_by_test_id("open-usage").click()
    win = opened.value
    win.wait_for_load_state()
    win.get_by_test_id("usage-window").wait_for(timeout=15000)
    expect(win.url != pg.url and "window=usage" in win.url, f"the usage window should be its own page: {win.url}")
    expect(pg.get_by_test_id("model-load-status").is_visible(), "the main window stays as it was")
    win.get_by_test_id("usage-session").wait_for(timeout=15000)                                  # ...on the conversation that was open
    for title in ("Tokens per response", "Response latency", "Where the time went", "Generation speed", "Running total of tokens"):
        expect(win.get_by_role("img", name=title).count() == 1, f"the window should chart '{title}'")
    for card in ("Tokens", "Responses", "Time to first token", "Response time", "Speed", "Processing time"):
        expect(win.get_by_text(card, exact=True).count() >= 1, f"the window should show the '{card}' figure")
    expect(win.locator("[data-testid=usage-table] tbody tr").count() >= 1, "every response should be listed")
    first_row = win.locator("[data-testid=usage-table] tbody tr").first.inner_text()
    expect("fake-coder" in first_row and "11" in first_row and "7" in first_row, f"the row should hold the model and the engine's token counts (11 in, 7 out): {first_row!r}")
    chart = win.get_by_role("img", name="Tokens per response")                                    # hovering a chart reads the exact values
    box = chart.bounding_box()
    win.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    win.get_by_test_id("chart-tooltip").first.wait_for(timeout=5000)
    tip = win.get_by_test_id("chart-tooltip").first.inner_text()
    expect("Input" in tip and "Output" in tip, f"the tooltip should show input and output tokens: {tip!r}")
    win.mouse.move(5, 5)

    responses = lambda: int(re.search(r"\d+", win.get_by_test_id("usage-card-responses").inner_text().split("\n")[1]).group())      # noqa: E731
    before = responses()
    send(pg, "A second prompt while the usage window is open")                                   # it follows the conversation live
    win.wait_for_function("(b) => parseInt(document.querySelector('[data-testid=usage-card-responses]').innerText.split('\\n')[1]) > b", arg=before, timeout=15000)
    expect(responses() > before, "the window should show the new response without being refreshed")

    reqs = []
    win.on("request", lambda r: reqs.append(r.url) if "/api/usage/" in r.url else None)
    win.wait_for_timeout(7000)                                                                    # idle: polling must stay modest (one at a time, every ~2 s)
    expect(len(reqs) <= 12, f"the window polled too often: {len(reqs)} requests in 7 s")
    expect(len(reqs) >= 2, "the window should keep polling while it is live")
    win.get_by_role("button", name="Pause live updates").click()
    win.wait_for_timeout(300)
    del reqs[:]
    win.wait_for_timeout(5000)
    expect(len(reqs) == 0, f"a paused window must not poll: {reqs}")
    win.get_by_role("button", name="Resume live updates").click()

    win.get_by_role("button", name="Conversation").click()                                       # any conversation can be chosen, and all of them compared
    win.get_by_role("option", name=re.compile("All conversations")).click()
    win.get_by_test_id("usage-all").wait_for(timeout=10000)
    expect(win.get_by_test_id("usage-all-row").count() >= 1, "the overview should list the conversations")
    win.get_by_test_id("usage-all-row").first.click()
    win.get_by_test_id("usage-session").wait_for(timeout=10000)

    http("GET", f"{st.api}/api/usage/sessions")                                                   # the main window is not slowed down by the other one
    t0 = time.monotonic()
    pg.get_by_role("button", name="Changes", exact=True).first.click()
    pg.get_by_role("button", name="Files", exact=True).first.click()
    expect(time.monotonic() - t0 < 3, "the main window should stay responsive while the usage window is open")
    win.close()
    expect(pg.get_by_test_id("model-load-status").is_visible(), "closing the usage window leaves the main window as it was")


@case("gui", "A chat with no folder saves its files in a folder of its own, says where, and the folder button under the prompt box moves it to a folder")
def gui_no_folder_chat(c):
    pg, st = c.page, c.stack
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-start-new").click()
    pg.wait_for_selector("[data-testid=chat-setup]", timeout=20000)
    pick(pg, "Chat model", "fake-coder")
    pg.get_by_test_id("chat-setup-start").click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    btn = pg.get_by_test_id("folder-button")                                          # the folder button sits under the prompt box
    btn.wait_for(timeout=10000)
    expect(pg.get_by_test_id("folder-name").inner_text() == "No folder", f"a new chat has no folder: {btn.inner_text()}")
    box, tb = pg.locator("textarea").first.bounding_box(), btn.bounding_box()
    expect(tb["y"] > box["y"] + box["height"] - 2, f"the folder button belongs below the prompt box: prompt {box}, button {tb}")
    expect("made when files are needed" in pg.get_by_test_id("folder-note").inner_text(), "before any file the button says a folder is made when needed")
    sid = http("GET", f"{st.api}/api/sessions")[0]["id"]
    ws = st.data / "workspace" / f"chat-{sid}" / "src"
    send(pg, "Say hello")
    pg.get_by_text("Hello from fake ollama").first.wait_for(timeout=30000)
    expect(not ws.exists(), "a plain conversation must not make a folder")

    send(pg, "CREATE the file")                                                       # the default mode asks before a write: approve it
    pg.get_by_test_id("approval-once").wait_for(timeout=30000)
    pg.get_by_test_id("approval-once").click()
    pg.get_by_text("Done.").first.wait_for(timeout=30000)
    expect((ws / "hello.py").exists() and "hi from e2e" in (ws / "hello.py").read_text(), f"the file should be saved in the chat's own folder {ws}")
    expect(pg.get_by_text("saves its files in").count() >= 1 and pg.get_by_text(str(ws)).count() >= 1, "the chat should say where the files are")
    pg.wait_for_function("() => document.querySelector('[data-testid=folder-note]')?.innerText.includes('files are in')", timeout=10000)
    expect(str(ws).split("/")[-3] in pg.get_by_test_id("folder-note").inner_text(), f"the button should say where the files are: {pg.get_by_test_id('folder-note').inner_text()}")
    expect(pg.get_by_test_id("workspace-card").count() == 0, "nothing is asked: the chat just works")

    btn.click()                                                                       # change the folder from the dropdown
    pg.get_by_test_id("folder-menu").wait_for(timeout=5000)
    expect(pg.get_by_test_id("folder-option").count() >= 1 and pg.get_by_test_id("folder-choose").count() == 1 and pg.get_by_test_id("folder-none").count() == 1, "the dropdown lists folders, Choose a folder and No folder")
    pg.get_by_test_id("folder-option").filter(has_text="proj").first.click()
    pg.wait_for_function("() => document.querySelector('[data-testid=folder-name]')?.innerText === 'proj'", timeout=15000)
    w = http("GET", f"{st.api}/api/sessions/{sid}/workspace")
    expect(w["folder"] is True and w["path"] == str(st.project_dir), f"the conversation should now work in the chosen folder: {w}")
    expect(pg.get_by_test_id("folder-note").count() == 0, "a conversation in a folder needs no extra note")
    pg.get_by_text("Say hello").first.wait_for(timeout=10000)                         # the conversation is still there

    pg.get_by_test_id("folder-button").click()                                        # and back to no folder
    pg.get_by_test_id("folder-none").click()
    pg.wait_for_function("() => document.querySelector('[data-testid=folder-name]')?.innerText === 'No folder'", timeout=15000)
    expect("files are in" in pg.get_by_test_id("folder-note").inner_text(), "its own folder is still there with the file")


@case("gui", "Zeus-Agentic Orchestrator: laid out like a chat session, seven approved stages, a failing test repaired, the timeline and report, a change request")
def gui_orchestrator(c):
    pg, st = c.page, c.stack
    proj = orch_project(st, "calcservice")
    work = Path(proj["path"])
    http("PUT", f"{st.api}/api/projects/{proj['id']}/permissions", {"mode": "trusted", "custom": {}})
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()                                  # the card sits beside New chat, Open folder and New project
    pg.get_by_test_id("orchestrator").wait_for(timeout=15000)
    expect(pg.get_by_test_id("orch-title").inner_text() == "Zeus-Agentic Orchestrator", "the heading names the Orchestrator")
    expect(pg.title() == "Zeus-Agentic Orchestrator", f"the window title should say so: {pg.title()}")
    pg.get_by_test_id("orch-right").wait_for(timeout=15000)                            # (the right pane appears with the first data)
    expect(pg.get_by_test_id("orch-sidebar").count() == 1 and pg.get_by_test_id("orch-stream").count() == 1 and pg.get_by_test_id("orch-prompt").count() == 1 and pg.get_by_test_id("orch-right").count() == 1,
           "left column, pipeline conversation with a prompt box, and right pane, like a chat session")
    pg.get_by_test_id("orch-project").filter(has_text="calcservice").click()
    pg.get_by_test_id("orch-intro").wait_for(timeout=10000)
    pg.get_by_test_id("orch-tab-settings").click()
    pg.get_by_test_id("orch-model-coding").select_option("fake-coder:1b")
    pg.get_by_test_id("orch-test-command").fill(f"{backend_python()} -m pytest -q tests")
    pg.get_by_test_id("orch-test-command").blur()
    pg.get_by_test_id("orch-tab-document").click()
    expect(pg.get_by_test_id("orch-run-2").is_disabled(), "stage 2 cannot start before stage 1 is approved")
    expect("Approve stage 1" in pg.get_by_test_id("orch-blocked-2").inner_text(), "and it says why")
    pg.wait_for_timeout(800)                                                            # (the settings are being saved: the box ignores Enter meanwhile)
    box = pg.get_by_test_id("orch-input")
    box.fill("A small calculator service with add and subtract")
    box.press("Enter")                                                                  # the request starts the requirements stage
    for n in range(1, 4):                                                               # approving a stage starts the next one by itself (no click on Run)
        pg.wait_for_selector(f"[data-testid=orch-stage-{n}][data-status=review]", timeout=60000)
        pg.get_by_test_id(f"orch-stage-{n}").locator("header").click()
        pg.wait_for_function(f"() => document.querySelector('[data-testid=orch-doc]')?.value.includes('Stage {n}')", timeout=10000)
        pg.get_by_test_id(f"orch-approve-{n}").click()
        pg.wait_for_selector(f"[data-testid=orch-stage-{n}][data-status=approved]", timeout=15000)
    pg.wait_for_selector("[data-testid=orch-stage-4][data-status=review]", timeout=60000)   # stage 4 ran on its own and now waits for approval
    expect(pg.get_by_test_id("orch-stage-5").get_attribute("data-status") == "pending", "stage 5 waits: auto proceed is off")
    expect(not pg.get_by_test_id("orch-auto").is_checked(), "auto proceed starts unchecked")
    pg.get_by_test_id("orch-auto").check()                                              # auto proceed: the waiting document is approved and the rest follows, repair included
    pg.wait_for_selector("[data-testid=orch-stage-7][data-status=approved]", timeout=120000)
    for n in range(1, 8):
        expect(pg.get_by_test_id(f"orch-stage-{n}").get_attribute("data-status") == "approved", f"stage {n} should be approved without anybody clicking")
    expect((work / "docs" / "01-srs.md").exists() and (work / "src" / "app.py").exists() and (work / "tests" / "test_app.py").exists(), "documents, code and tests should be written in the project")
    results = (work / "docs" / "07-test-results.md").read_text()
    expect("Verdict: PASSED" in results and "== 2" in (work / "tests" / "test_app.py").read_text(), "the repair should fix the test and verification should pass")
    pg.get_by_test_id("orch-tab-timeline").click()
    pg.get_by_test_id("orch-repair").first.wait_for(timeout=10000)
    expect(pg.get_by_test_id("orch-tests").count() == 2 and "failed" in pg.get_by_test_id("orch-tests").first.inner_text(), "the failing test run and the repair appear on the timeline")
    expect(pg.get_by_test_id("orch-tl-stage-7").get_attribute("data-status") == "approved", "stage 7 is approved on the timeline")
    pg.get_by_test_id("orch-tab-report").click()
    pg.get_by_test_id("orch-report").wait_for(timeout=10000)
    expect(pg.get_by_test_id("orch-report-row-7").inner_text().count("1") >= 1 and "Repair rounds: 1" in pg.get_by_test_id("orch-report-totals").inner_text(), "the report counts the repair round")
    pg.get_by_test_id("orch-export").click()
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-export]')?.innerText.includes('Written')", timeout=10000)
    expect("Repair rounds: 1" in (work / "docs" / "08-run-report.md").read_text(), "docs/08-run-report.md should be written")
    pg.get_by_test_id("orch-tab-usage").click()                                         # the existing Usage panel is reused
    pg.get_by_test_id("orch-tab-document").click()
    state = json.loads((work / ".zeus" / "orchestrator" / "state.json").read_text())
    expect(all(v["status"] == "approved" for v in state["stages"].values()), f"every stage should be approved in state.json: {state['stages']}")
    expect(any((work / ".zeus" / "orchestrator" / "runs").glob("*.jsonl")), "the run log should exist")

    pg.get_by_test_id("orch-mode-change").click()                                       # a change request marks the stages from the code on for redoing
    pg.get_by_test_id("orch-input").fill("fix the rounding bug in add")
    pg.get_by_test_id("orch-input").press("Enter")
    pg.wait_for_selector("[data-testid=orch-stage-5][data-status=stale]", timeout=15000)
    pg.wait_for_selector("[data-testid=orch-stage-4][data-status=approved]", timeout=5000)
    expect("fix the rounding bug" in (work / "docs" / "CHANGELOG.md").read_text(), "the change is recorded in docs/CHANGELOG.md")
    pg.get_by_test_id("orch-tab-document").click()                                      # the Document tab: the documents created (top) and the one picked (below)
    pg.wait_for_function("() => document.querySelectorAll('[data-testid=orch-doc-item]').length >= 8", timeout=10000)
    names = pg.locator("[data-testid=orch-doc-item]").evaluate_all("els => els.map(e => e.dataset.name)")
    expect({"01-srs.md", "07-test-results.md", "08-run-report.md", "CHANGELOG.md"} <= set(names), f"the list should hold every document created: {names}")
    expect(pg.get_by_test_id("orch-doc-list").bounding_box()["y"] < pg.get_by_test_id("orch-doc").bounding_box()["y"], "the list is above the document")
    pg.locator("[data-testid=orch-doc-item][data-name='CHANGELOG.md']").click()
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-doc]')?.value.includes('fix the rounding bug')", timeout=10000)
    expect(pg.get_by_test_id("orch-doc").get_attribute("readonly") is not None, "a document that is not a stage's is read only")
    pg.locator("[data-testid=orch-doc-item][data-name='02-system-spec.md']").click()
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-doc]')?.value.includes('Stage 2')", timeout=10000)
    expect(pg.get_by_test_id("orch-doc").get_attribute("readonly") is None and pg.get_by_test_id("orch-stage-2").get_attribute("aria-current") == "true", "a stage's document opens editable and selects its stage")
    pg.get_by_test_id("orch-back").click()
    pg.get_by_test_id("welcome").wait_for(timeout=10000)
    expect(pg.title() == "Zeus-Agent", f"the title goes back: {pg.title()}")


@case("gui", "Token usage window: Export saves the data as JSON, Import shows a file (not live), and a bad file is refused")
def gui_usage_export_import(c):
    pg, st = c.page, c.stack
    if pg.get_by_test_id("open-usage").count() == 0:
        if pg.get_by_test_id("welcome").count() == 0:
            pg.get_by_test_id("go-welcome").click()
        pg.get_by_test_id("recent-project").first.click()
        pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    with pg.context.expect_page() as opened:
        pg.get_by_test_id("open-usage").click()
    win = opened.value
    win.wait_for_load_state()
    win.get_by_test_id("usage-session").wait_for(timeout=15000)
    with win.expect_download(timeout=15000) as dl:                                           # Export: the conversation on screen, as a JSON file
        win.get_by_test_id("usage-export").click()
    out = st.tmp / "usage-export.json"
    dl.value.save_as(out)
    doc = json.loads(out.read_text())
    expect(doc["format"] == "zeus-usage" and doc["version"] == 1 and doc["scope"] == "session" and len(doc["sessions"]) == 1, f"the file should be a one-conversation usage export: {list(doc)}")
    turns = doc["sessions"][0]["turns"]
    expect(turns and turns[0]["prompt_tokens"] == 11 and turns[0]["completion_tokens"] == 7 and str(st.tmp) not in out.read_text(), "the file holds the model calls and no folder paths")
    win.get_by_test_id("usage-note").wait_for(timeout=5000)
    expect("Saved" in win.get_by_test_id("usage-note").inner_text(), "the window says where it went")

    doc["sessions"][0]["title"] = "From another computer"                                 # a file made elsewhere
    other = st.tmp / "usage-other.json"
    other.write_text(json.dumps(doc))
    win.get_by_test_id("usage-import-input").set_input_files(str(other))
    win.get_by_test_id("usage-imported-banner").wait_for(timeout=10000)
    expect("usage-other.json" in win.get_by_test_id("usage-imported-banner").inner_text() and win.get_by_test_id("usage-live").get_attribute("data-live") == "file", "the banner names the file and the window is no longer live")
    win.get_by_test_id("usage-session").wait_for(timeout=10000)
    for title in ("Tokens per response", "Response latency", "Where the time went"):
        expect(win.get_by_role("img", name=title).count() == 1, f"the imported data should be charted: {title}")
    expect("fake-coder" in win.locator("[data-testid=usage-table] tbody tr").first.inner_text(), "the imported calls are listed")
    expect("From another computer" in win.get_by_label("Conversation").inner_text(), "the picker lists the imported conversation")

    bad = st.tmp / "usage-bad.json"                                                        # a file that is not a usage export
    bad.write_text('{"hello": "world"}')
    win.get_by_test_id("usage-import-input").set_input_files(str(bad))
    win.wait_for_function("() => document.querySelector('[data-testid=usage-note]')?.innerText.includes('not a Zeus-Agent token usage export')", timeout=5000)
    expect(win.get_by_test_id("usage-imported-banner").count() == 1, "a refused file leaves what was on screen")

    win.get_by_test_id("usage-back-live").click()
    win.get_by_test_id("usage-imported-banner").wait_for(state="detached", timeout=5000)
    win.wait_for_function("() => document.querySelector('[data-testid=usage-live]')?.dataset.live === 'on'", timeout=10000)
    win.close()


@case("gui", "Orchestrator: creating a project from inside it stays in the Orchestrator (it does not switch to a chat session)")
def gui_orchestrator_stays(c):
    pg, st = c.page, c.stack
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-sidebar").wait_for(timeout=15000)
    ws = st.tmp / "orch-workspace"
    ws.mkdir(exist_ok=True)
    http("PUT", f"{st.api}/api/orchestrator/workspace", {"path": str(ws)})              # (the native folder picker cannot be driven: choose it through the API)
    pg.reload()
    pg.get_by_test_id("welcome").wait_for(timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-workspace-path").wait_for(timeout=15000)
    pg.get_by_test_id("orch-new-project").click()
    pg.get_by_test_id("orch-new-name").fill("stayproj")
    expect(str(ws) in pg.get_by_test_id("orch-new-path").inner_text(), "the dialog shows the folder inside the workspace")
    pg.get_by_test_id("orch-new-create").click()
    pg.get_by_test_id("orch-project").filter(has_text="stayproj").wait_for(timeout=15000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-project][data-active=true]')?.innerText.includes('stayproj')", timeout=10000)
    expect((ws / "stayproj").is_dir(), "the folder is made inside the workspace")
    expect(pg.get_by_test_id("orch-title").is_visible() and pg.get_by_test_id("model-load-status").count() == 0 and pg.get_by_test_id("chat-setup").count() == 0,
           "the new project is selected in the Orchestrator, not opened as a chat")
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-project-line]')?.innerText.includes('stayproj')", timeout=10000)      # and the pipeline shows it


@case("gui", "Orchestrator projects and normal projects are kept apart; a normal project inside the workspace can become an Orchestrator project and go back")
def gui_orchestrator_kinds(c):
    pg, st = c.page, c.stack
    ws = st.tmp / "orch-workspace"
    ws.mkdir(exist_ok=True)
    http("PUT", f"{st.api}/api/orchestrator/workspace", {"path": str(ws)})
    inside, outside = ws / "chatinside", st.tmp / "chatoutside"
    inside.mkdir(exist_ok=True)
    outside.mkdir(exist_ok=True)
    http("POST", f"{st.api}/api/projects", {"path": str(inside)})
    http("POST", f"{st.api}/api/projects", {"path": str(outside)})
    http("POST", f"{st.api}/api/orchestrator/projects", {"name": "pipeonly"})
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("recent-project").first.wait_for(timeout=15000)
    recent = pg.get_by_test_id("recent-project").all_inner_texts()
    expect(any("chatinside" in t for t in recent) and not any("pipeonly" in t for t in recent), f"the start page lists normal projects only: {recent}")
    pg.get_by_test_id("recent-project").filter(has_text="chatinside").click()          # the chat sidebar: only the project below the workspace can become an Orchestrator project
    pg.get_by_test_id("go-welcome").wait_for(timeout=30000)
    row = pg.locator("div.group").filter(has_text="chatinside").first
    row.hover()
    expect(row.get_by_test_id("make-orchestrator").count() == 1, "a project below the workspace offers Make Orchestrator project")
    expect(pg.locator("div.group").filter(has_text="chatoutside").first.get_by_test_id("make-orchestrator").count() == 0, "a project outside the workspace does not")
    expect(pg.locator("div.group").filter(has_text="pipeonly").count() == 0, "an Orchestrator project is not in the normal list")
    row.get_by_test_id("make-orchestrator").click(force=True)
    pg.get_by_test_id("confirm-ok").click()
    pg.get_by_test_id("welcome").wait_for(timeout=15000)                               # it leaves the chat list (and the open one closes)
    expect(not any("chatinside" in t for t in pg.get_by_test_id("recent-project").all_inner_texts()), "it is gone from the normal projects")
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-project").filter(has_text="chatinside").wait_for(timeout=15000)
    expect(pg.get_by_test_id("orch-project").filter(has_text="pipeonly").count() == 1, "the Orchestrator lists its projects")
    expect(pg.get_by_test_id("orch-project").filter(has_text="chatoutside").count() == 0, "and not the normal ones")
    pg.get_by_test_id("orch-project").filter(has_text="chatinside").hover()
    pg.get_by_test_id("orch-release").first.click(force=True)                           # and back
    pg.wait_for_function("() => [...document.querySelectorAll('[data-testid=orch-project]')].every(e => !e.innerText.includes('chatinside'))", timeout=10000)
    pg.get_by_test_id("orch-candidates").wait_for(timeout=10000)
    expect("chatinside" in pg.get_by_test_id("orch-candidates").inner_text(), "it is offered again under Normal projects in the workspace")
    pg.get_by_test_id("orch-adopt").first.click()                                       # adopt from the Orchestrator side
    pg.get_by_test_id("orch-project").filter(has_text="chatinside").wait_for(timeout=10000)


@case("gui", "Orchestrator studio: several workspace folders, several pipelines in a project, every agent, log and flow in one place")
def gui_orchestrator_studio(c):
    pg, st = c.page, c.stack
    ws2 = st.tmp / "orch-workspace-2"
    ws2.mkdir(exist_ok=True)
    http("PUT", f"{st.api}/api/orchestrator/workspace", {"path": str(ws2)})              # a second workspace folder (the first is already set by the earlier cases)
    a = http("POST", f"{st.api}/api/orchestrator/projects", {"name": "studio-a"})["project"]
    b = http("POST", f"{st.api}/api/orchestrator/projects", {"name": "studio-b", "workspace": str(ws2)})["project"]
    for pr in (a, b):
        http("PUT", f"{st.api}/api/projects/{pr['id']}/permissions", {"mode": "trusted", "custom": {}})
        http("PUT", f"{st.api}/api/orchestrator/{pr['id']}/setup", {"request": f"build {pr['name']}", "models": {"coding": "fake-coder:1b"}})
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-sidebar").wait_for(timeout=15000)
    expect(pg.get_by_test_id("orch-workspace-item").count() >= 2, "several workspace folders are listed")
    pg.get_by_test_id("orch-project").filter(has_text="studio-a").click()                # a second pipeline in studio-a, from the sidebar
    pg.get_by_test_id("orch-new-pipeline").first.click()
    pg.get_by_test_id("name-input").fill("Export feature")
    pg.get_by_test_id("name-ok").click()
    pg.locator("[data-testid=orch-pipeline][data-pipeline=export-feature]").wait_for(timeout=10000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-project-line]')?.innerText.includes('Export feature')", timeout=10000)
    pg.get_by_test_id("orch-input").fill("Add a CSV export")                             # the request of this pipeline starts its stage 1
    pg.get_by_test_id("orch-input").press("Enter")
    pg.wait_for_selector("[data-testid=orch-stage-1][data-status=review]", timeout=60000)
    expect((Path(a["path"]) / "docs" / "export-feature" / "01-srs.md").exists() and not (Path(a["path"]) / "docs" / "01-srs.md").exists(), "the second pipeline writes in its own docs folder")
    pg.locator("[data-testid=orch-pipeline][data-pipeline=main]").first.click()          # the main pipeline of the same project is separate: it has not started
    pg.wait_for_selector("[data-testid=orch-stage-1][data-status=pending]", timeout=10000)
    http("POST", f"{st.api}/api/orchestrator/{b['id']}/stages/1/run", {"feedback": ""})  # and another project in the other workspace runs too
    for _ in range(100):
        v = http("GET", f"{st.api}/api/orchestrator/{b['id']}")
        if v["stages"][0]["status"] == "review":
            break
        time.sleep(0.2)

    pg.get_by_test_id("orch-studio-button").click()                                     # the studio
    pg.get_by_test_id("orch-studio").wait_for(timeout=10000)
    expect(pg.get_by_test_id("orch-title").inner_text() == "Zeus-Agentic Orchestrator", "the heading stays")
    pg.wait_for_function("() => document.querySelectorAll('[data-testid=studio-card]').length >= 3", timeout=15000)
    cards = pg.locator("[data-testid=studio-card]").evaluate_all("els => els.map(e => e.dataset.project + '/' + e.dataset.pipeline)")
    expect({"studio-a/main", "studio-a/export-feature", "studio-b/main"} <= set(cards), f"the studio lists every pipeline of every workspace: {cards}")
    expect(pg.get_by_test_id("studio-workspace").count() >= 2, "grouped by workspace folder")
    expect(pg.get_by_test_id("studio-workspace-badge").count() >= 1, "the workspace group says something waits to be approved")
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-workspace-badge]') && document.querySelector('[data-testid=orch-studio-badge]')", timeout=10000)   # (the sidebar polls every 4 s)
    expect(pg.get_by_test_id("orch-workspace-badge").count() >= 1 and pg.get_by_test_id("orch-studio-badge").count() == 1, "the workspace folder and the Studio button carry the marker too")
    waiting = int(pg.get_by_test_id("studio-tile-waiting").inner_text().split()[0])
    expect(waiting >= 2, f"two documents wait for approval: {waiting}")
    card = pg.locator("[data-testid=studio-card][data-project=studio-b]").first
    expect("Waiting for your approval" in card.get_by_test_id("studio-status").inner_text(), "the card says what it waits for")
    card.click()
    pg.get_by_test_id("studio-flow").wait_for(timeout=5000)
    expect("studio-b" in pg.get_by_test_id("studio-flow").inner_text() and pg.get_by_test_id("studio-flow").get_by_test_id("flow-node-1").get_attribute("data-status") == "review", "the flow of the selected pipeline")
    expect(pg.get_by_test_id("studio-agents-idle").count() == 1, "no agent is working now")
    pg.get_by_test_id("studio-log-creations").click()                                    # the creation log: the documents the agents wrote
    pg.wait_for_function("() => [...document.querySelectorAll('[data-testid=studio-log-item]')].some(e => e.innerText.includes('docs/export-feature/01-srs.md'))", timeout=15000)
    items = " ".join(pg.get_by_test_id("studio-log-item").all_inner_texts())
    expect("docs/01-srs.md" in items and "created" in items, f"the creation log lists the files made by the agents: {items[:200]}")
    pg.get_by_test_id("studio-log-activity").click()
    pg.wait_for_function("() => [...document.querySelectorAll('[data-testid=studio-log-item]')].some(e => e.innerText.includes('requirements analyst started stage 1'))", timeout=15000)
    pg.get_by_test_id("studio-log-filter").select_option(index=1)
    expect(pg.get_by_test_id("studio-log-item").count() >= 1, "the log can be filtered to one pipeline")

    http("POST", f"{st.api}/api/orchestrator/{b['id']}/stages/1/approve", {})            # an agent working shows up under "Agents at work"
    pg.wait_for_function("() => document.querySelector('[data-testid=studio-tile-running]')?.innerText.startsWith('1') || document.querySelector('[data-testid=studio-agent]') || document.querySelector('[data-testid=studio-tile-waiting]')", timeout=20000)
    card.get_by_test_id("studio-open").click()                                           # Open goes to that pipeline
    pg.get_by_test_id("orch-stream").wait_for(timeout=10000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-project-line]')?.innerText.includes('studio-b')", timeout=10000)
    expect(pg.get_by_test_id("orch-studio").count() == 0, "back in the pipeline view")


@case("gui", "Orchestrator: a yellow exclamation mark for pending approvals, a Kanban board of the phases, and panes that can be resized with the mouse")
def gui_orchestrator_board_and_panes(c):
    pg, st = c.page, c.stack
    proj = orch_project(st, "kanbanproj")
    work = Path(proj["path"])
    http("PUT", f"{st.api}/api/projects/{proj['id']}/permissions", {"mode": "trusted", "custom": {}})
    http("PUT", f"{st.api}/api/orchestrator/{proj['id']}/setup", {"request": "A tiny library", "models": {"coding": "fake-coder:1b"}})
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    row = pg.get_by_test_id("orch-project").filter(has_text="kanbanproj")
    row.click()
    pg.get_by_test_id("orch-right").wait_for(timeout=15000)
    expect(row.get_by_test_id("orch-pending-badge").count() == 0 and pg.get_by_test_id("orch-waiting").count() == 0, "nothing waits for approval yet: no exclamation mark")

    pg.get_by_test_id("orch-run-1").click()                                             # stage 1 writes its document and waits
    pg.wait_for_selector("[data-testid=orch-stage-1][data-status=review]", timeout=60000)
    row.get_by_test_id("orch-pending-badge").wait_for(timeout=10000)
    expect("1 document" in (row.get_by_test_id("orch-pending-badge").get_attribute("title") or ""), "the exclamation mark next to the project says how many wait")
    expect("1 approval needed" in pg.get_by_test_id("orch-waiting").inner_text(), "and so does the header")

    pg.get_by_test_id("orch-layout-board").click()                                      # the board
    pg.get_by_test_id("orch-board").wait_for(timeout=5000)
    counts = {k: pg.get_by_test_id(f"orch-col-count-{k}").inner_text() for k in ("todo", "progress", "approval", "failed", "done")}
    expect(counts == {"todo": "6", "progress": "0", "approval": "1", "failed": "0", "done": "0"}, f"the phases sit in their columns: {counts}")
    drag_card(pg, 1, "progress")    # not allowed: it is written already; the board says why and nothing changes
    pg.get_by_text("Redo with feedback").first.wait_for(timeout=5000)                 # the board says why
    expect(pg.get_by_test_id("orch-col-count-approval").inner_text() == "1", "a refused drop changes nothing")
    drag_card(pg, 1, "done")        # drop on Done = approve; the next stage starts by itself
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-col-count-done]')?.innerText === '1'", timeout=15000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-col-count-approval]')?.innerText === '1' && document.querySelector('[data-testid=orch-card-2]')?.dataset.status === 'review'", timeout=60000)
    expect(pg.get_by_test_id("orch-col-count-todo").inner_text() == "5", "the board follows the pipeline")
    pg.get_by_test_id("orch-card-approve-2").click()                                    # the button on the card does the same
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-col-count-done]')?.innerText === '2'", timeout=15000)
    pg.get_by_test_id("orch-layout-pipeline").click()
    pg.get_by_test_id("orch-stage-1").wait_for(timeout=5000)

    left, right = pg.get_by_test_id("orch-sidebar").bounding_box()["width"], pg.get_by_test_id("orch-right").bounding_box()["width"]   # the panes follow the mouse
    handle = pg.get_by_role("separator", name="Resize left pane").bounding_box()
    pg.mouse.move(handle["x"] + 1, handle["y"] + 200)
    pg.mouse.down()
    pg.mouse.move(handle["x"] + 101, handle["y"] + 200, steps=6)
    pg.mouse.up()
    wider = pg.get_by_test_id("orch-sidebar").bounding_box()["width"]
    expect(95 <= wider - left <= 105, f"dragging the left edge 100px right should widen the left pane by about 100px: {left} -> {wider}")
    handle = pg.get_by_role("separator", name="Resize right pane").bounding_box()
    pg.mouse.move(handle["x"] + 1, handle["y"] + 200)
    pg.mouse.down()
    pg.mouse.move(handle["x"] - 79, handle["y"] + 200, steps=6)
    pg.mouse.up()
    wider_r = pg.get_by_test_id("orch-right").bounding_box()["width"]
    expect(75 <= wider_r - right <= 85, f"dragging the right edge 80px left should widen the right pane by about 80px: {right} -> {wider_r}")
    pg.reload()
    pg.get_by_test_id("welcome").wait_for(timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-project").filter(has_text="kanbanproj").click()
    pg.get_by_test_id("orch-right").wait_for(timeout=15000)
    expect(abs(pg.get_by_test_id("orch-sidebar").bounding_box()["width"] - wider) <= 1 and abs(pg.get_by_test_id("orch-right").bounding_box()["width"] - wider_r) <= 1, "the widths are remembered")
    handle = pg.get_by_role("separator", name="Resize left pane").bounding_box()
    pg.mouse.dblclick(handle["x"] + 1, handle["y"] + 200)
    expect(abs(pg.get_by_test_id("orch-sidebar").bounding_box()["width"] - 200) <= 1, "a double click puts the pane back to its smallest width")


@case("gui", "Browser tool opens a generated page and a started web service by itself; the file tree has an open-in-browser button and a right-click menu")
def gui_browser_auto_and_file_menu(c):
    pg, st = c.page, c.stack
    proj = next(p for p in http("GET", f"{st.api}/api/projects") if p["path"].endswith("/proj"))
    http("PUT", f"{st.api}/api/projects/{proj['id']}/permissions", {"mode": "trusted", "custom": {}})
    (st.project_dir / "plain.py").write_text("print(1)\n")
    enter(pg, st.ui)
    pg.get_by_role("button", name="Files", exact=True).first.click()

    send(pg, "WRITE_PAGE please")                                                      # an HTML file the agent wrote opens in the Browser tool
    pg.get_by_test_id("browser-frame").wait_for(timeout=30000)
    frame = pg.frame_locator("[data-testid=browser-frame]")
    frame.locator("#hi").wait_for(timeout=15000)
    expect("Hello from the agent page" in frame.locator("#hi").inner_text(), "the generated page should show in the tool")
    expect("/serve/page.html" in pg.get_by_test_id("browser-address").input_value(), "the address is the served project file")
    pg.get_by_test_id("browser-auto").wait_for()

    pg.get_by_role("button", name="Files", exact=True).first.click()                  # the open-in-browser button sits at the right of the HTML file
    row = pg.locator("[data-testid=tree-row][data-path='page.html']")
    row.wait_for(timeout=15000)
    expect(pg.locator("[data-testid=tree-row][data-path='plain.py'] [data-testid=open-in-browser]").count() == 0, "only web pages get the button")
    box, btn = row.bounding_box(), row.get_by_test_id("open-in-browser").bounding_box()
    expect(btn["x"] > box["x"] + box["width"] * 0.7, f"the button belongs at the right end of the row: row {box}, button {btn}")
    pg.get_by_role("button", name="Browser", exact=True).first.click()
    pg.get_by_test_id("browser-address").fill("about:blank")
    pg.get_by_role("button", name="Files", exact=True).first.click()
    row.get_by_test_id("open-in-browser").click()
    pg.get_by_test_id("browser-frame").wait_for(timeout=15000)
    expect("/serve/page.html" in pg.get_by_test_id("browser-address").input_value(), "the button opens the file in the Browser tool")

    pg.get_by_role("button", name="Files", exact=True).first.click()
    row.click(button="right")                                                          # the right-click menu of a file
    pg.get_by_test_id("context-menu").wait_for(timeout=5000)
    for tid in ("ctx-open", "ctx-open-browser", "ctx-reveal", "ctx-open-with", "ctx-copy-path", "ctx-copy-rel", "ctx-rename", "ctx-delete"):
        expect(pg.get_by_test_id(tid).count() == 1, f"the file menu should offer {tid}")
    pg.keyboard.press("Escape")
    pg.get_by_test_id("context-menu").wait_for(state="detached", timeout=5000)
    pg.locator("[data-testid=tree-row][data-path='plain.py']").click(button="right")   # not a web page: no open-in-browser entry
    pg.get_by_test_id("context-menu").wait_for(timeout=5000)
    expect(pg.get_by_test_id("ctx-open-browser").count() == 0, "a .py file has no Open in browser")
    pg.keyboard.press("Escape")

    pg.locator("[data-testid=tree-row][data-path='page.html']").click(button="right")  # rename, then delete through the menu
    pg.get_by_test_id("ctx-rename").click()
    pg.get_by_test_id("name-input").fill("renamed.html")
    pg.get_by_test_id("name-ok").click()
    pg.locator("[data-testid=tree-row][data-path='renamed.html']").wait_for(timeout=15000)
    expect((st.project_dir / "renamed.html").exists() and not (st.project_dir / "page.html").exists(), "the file should be renamed on disk")
    pg.locator("[data-testid=tree-row][data-path='renamed.html']").click(button="right")
    pg.get_by_test_id("ctx-delete").click()
    pg.get_by_test_id("confirm-ok").click()
    pg.locator("[data-testid=tree-row][data-path='renamed.html']").wait_for(state="detached", timeout=15000)
    expect(not (st.project_dir / "renamed.html").exists(), "the file should be gone")
    pg.get_by_test_id("file-tree").click(button="right", position={"x": 20, "y": 400})   # the empty area: new file / folder
    pg.get_by_test_id("ctx-new-file").click()
    pg.get_by_test_id("name-input").fill("fresh.txt")
    pg.get_by_test_id("name-ok").click()
    pg.locator("[data-testid=tree-row][data-path='fresh.txt']").wait_for(timeout=15000)

    pg.get_by_role("button", name="Browser", exact=True).first.click()                 # a web service started by a command opens by itself
    pg.get_by_test_id("browser-address").fill("about:blank")
    send(pg, "START_SERVER please")
    pg.wait_for_function("() => document.querySelector('[data-testid=browser-address]')?.value.includes('18731')", timeout=30000)
    pg.get_by_test_id("browser-frame").wait_for(timeout=20000)
    pg.get_by_role("button", name=re.compile("Stop")).click()                          # the server keeps running until stopped
    pg.wait_for_selector("text=Generation stopped", timeout=20000)


@case("gui", "New agent and Skills: saved as files in the project's .zeus or ~/.zeus, an agent can start a chat, /<skill> applies a skill")
def gui_agents_and_skills(c):
    pg, st = c.page, c.stack
    enter(pg, st.ui)
    proj_zeus = st.project_dir / ".zeus"
    # an agent for this project
    pg.get_by_test_id("sidebar-new-agent").click()
    pg.get_by_test_id("kit-dialog").wait_for(timeout=10000)
    expect(pg.get_by_test_id("kit-empty").is_visible(), "no agents should exist yet")
    pg.get_by_test_id("kit-name").fill("Haiku bot")
    pg.get_by_test_id("kit-description").fill("Answers in haiku")
    pg.get_by_test_id("kit-instructions").fill("Always answer in a haiku.")
    expect("/.zeus/agents/" in pg.get_by_test_id("kit-where").inner_text(), "the dialog should show where the agent is saved")
    pg.get_by_test_id("kit-save").click()
    pg.get_by_test_id("kit-item").first.wait_for(timeout=10000)
    f = proj_zeus / "agents" / "haiku-bot.md"
    expect(f.is_file() and "Always answer in a haiku." in f.read_text() and "name: Haiku bot" in f.read_text(), "the agent should be a Markdown file in <project>/.zeus/agents")
    pg.get_by_role("button", name="Close", exact=True).first.click()
    # a skill for every project
    pg.get_by_test_id("sidebar-skills").click()
    pg.get_by_test_id("kit-name").fill("Release notes")
    pg.get_by_test_id("kit-description").fill("How we write release notes")
    pg.get_by_test_id("kit-instructions").fill("Group the notes by feature.")
    pick(pg, "Save for", "All projects")
    pg.get_by_test_id("kit-save").click()
    pg.get_by_test_id("kit-item").first.wait_for(timeout=10000)
    sk = st.home / "skills" / "release-notes" / "SKILL.md"
    expect(sk.is_file() and "Group the notes by feature." in sk.read_text(), f"the skill should be saved in the user's zeus folder: {sk}")
    pg.get_by_role("button", name="Close", exact=True).first.click()
    # a chat that starts with the agent
    pg.get_by_test_id("sidebar-new-chat").click()
    pg.wait_for_selector("[data-testid=chat-setup]", timeout=20000)
    pick(pg, "Chat agent", "Haiku bot")
    pg.get_by_test_id("chat-setup-start").click()
    pg.get_by_test_id("agent-chip").wait_for(timeout=20000)
    expect("haiku-bot" in pg.get_by_test_id("agent-chip").inner_text(), "the chat should show its agent")
    mine = [x for x in http("GET", f"{st.api}/api/sessions") if x.get("agent") == "haiku-bot"]
    expect(len(mine) == 1, f"the session should remember its agent: {mine}")
    # /<skill> applies the skill to that request
    pg.wait_for_timeout(500)
    box = pg.locator("textarea").first
    box.fill("/release-notes summarise the week")
    box.press("Enter")
    pg.get_by_text("Hello from fake ollama").last.wait_for(timeout=30000)
    msgs = http("GET", f"{st.api}/api/sessions/{mine[0]['id']}/messages")
    first = next(m for m in msgs if m["role"] == "user")["content"]
    expect("[Skill: Release notes]" in first and "Group the notes by feature." in first and first.endswith("summarise the week"), f"the skill should travel with the request: {first!r}")
    sent = json.dumps(st.ollama_requests()[-1])
    expect("Always answer in a haiku." in sent, "the agent's instructions should be in what the model is sent")
    # clean up through the interface (and the folders it made go with the last entry)
    for kind_btn in ("sidebar-new-agent", "sidebar-skills"):
        pg.get_by_test_id(kind_btn).click()
        pg.get_by_test_id("kit-delete").first.wait_for(timeout=10000)
        pg.get_by_test_id("kit-delete").first.click()
        pg.get_by_test_id("confirm-ok").click()
        pg.get_by_test_id("kit-empty").wait_for(timeout=10000)
        pg.get_by_role("button", name="Close", exact=True).first.click()
    expect(not (proj_zeus / "agents").exists() and not (st.home / "skills").exists(), "deleting the last entry should leave no empty folder")


@case("gui", "App loads with Ollama as the only engine: a model dropdown and no engine choice")
def gui_layout(c):
    pg = c.page
    enter(pg, c.stack.ui)
    new_chat(pg)
    expect(model_btn(pg).is_visible(), "the model dropdown should be shown")
    expect(pg.get_by_role("button", name="Engine").count() == 0, "there is no engine to choose: Zeus-Agent runs its models with Ollama")
    expect("llama.cpp" not in pg.locator("header").inner_text().lower(), "llama.cpp is not part of Zeus-Agent")


@case("gui", "Ollama: choose a model, chat, and the agent creates a file through a tool call")
def gui_ollama_chat(c):
    pg = c.page
    pick(pg, "Model", "fake-coder")
    send(pg, "Say hello")
    pg.get_by_text("Hello from fake ollama").first.wait_for(timeout=30000)
    send(pg, "CREATE the file")
    pg.get_by_text("Done.").first.wait_for(timeout=30000)
    f = c.stack.project_dir / "hello.py"
    expect(f.exists() and "hi from e2e" in f.read_text(), "hello.py was not created by the tool call")


@case("gui", "A file the agent created opens in the lazily loaded editor (diff view)")
def gui_editor_lazy(c):
    pg = c.page
    pg.get_by_role("button", name="Files", exact=True).first.click()
    pg.get_by_role("button", name="hello.py").last.click()          # the file tree entry (the chat card above it also names hello.py)
    pg.wait_for_selector(".monaco-diff-editor, .monaco-editor", timeout=30000)
    try:
        pg.wait_for_function("() => [...document.querySelectorAll('.monaco-diff-editor, .monaco-editor')].some(e => e.innerText.replace(/\\u00a0/g, ' ').includes('hi from e2e'))", timeout=15000)
    except Exception:
        raise AssertionError("the editor does not show the file's content")
    finally:
        pg.get_by_role("button", name="Close file").click()      # leave the layout as the other cases expect it


@case("gui", "Typing / opens the command menu; filtering, arrows and Tab work")
def gui_slash_menu(c):
    pg = c.page
    box = pg.locator("textarea").first
    box.fill("/")
    pg.wait_for_selector("[data-testid=slash-menu]")
    names = pg.locator("[data-testid^=slash-]").evaluate_all("els => els.map(e => e.getAttribute('data-testid'))")
    for want in ("slash-context", "slash-compact", "slash-memory", "slash-remember", "slash-summary", "slash-best", "slash-help"):
        expect(want in names, f"{want} missing from the menu: {names}")
    box.fill("/mem")
    expect(pg.locator("[data-testid=slash-memory]").count() == 1 and pg.locator("[data-testid=slash-compact]").count() == 0, "menu does not filter")
    box.press("Tab")
    expect(box.input_value() == "/memory ", f"Tab should complete the command: {box.input_value()!r}")
    box.fill("/rem")
    box.press("Enter")                                           # a command that needs an argument waits for it
    expect(box.input_value() == "/remember ", f"Enter should complete /remember: {box.input_value()!r}")
    box.press("Escape")
    box.fill("")


@case("gui", "/remember saves a note that a brand-new conversation starts with")
def gui_memory_cross_session(c):
    pg = c.page
    box = pg.locator("textarea").first
    box.fill("/remember Tests run with .venv/bin/pytest -q")
    box.press("Enter")
    pg.get_by_text("Saved to project memory").first.wait_for(timeout=20000)
    mem = c.stack.project_dir / ".zeus" / "memory.md"
    expect(mem.exists() and "Tests run with .venv/bin/pytest -q" in mem.read_text(), "memory file was not written")
    expect(mem.stat().st_mode & 0o777 == 0o600, "memory file must be private")
    new_chat(pg)
    n = len(c.stack.ollama_requests())
    send(pg, "Say hello")
    pg.get_by_text("Hello from fake ollama").last.wait_for(timeout=30000)
    req = c.stack.ollama_requests()[n]
    system = req[0]["content"]
    expect("Tests run with .venv/bin/pytest -q" in system and "Project memory" in system, "the new conversation was not given the project memory")
    expect([m["role"] for m in req] == ["system", "user"], f"a new conversation must not carry the old one: {[m['role'] for m in req]}")


@case("gui", "/context shows the meter; /compact summarises older turns and the model then receives the summary")
def gui_compact(c):
    pg = c.page
    for i in range(3):
        send(pg, f"Say hello number {i}")
        pg.get_by_text("Hello from fake ollama").nth(i + 1).wait_for(timeout=30000)
    box = pg.locator("textarea").first
    box.fill("/context")
    box.press("Enter")
    pg.wait_for_selector("[data-testid=context-meter]", timeout=20000)
    expect("messages are sent to the model" in pg.inner_text("[data-testid=local-card] >> nth=-1"), "context card incomplete")
    expect(pg.get_by_test_id("context-chip").count() == 1, "the context chip is missing next to the prompt")
    box.fill("/compact")
    box.press("Enter")
    pg.get_by_text("Conversation summarised").first.wait_for(timeout=60000)
    ctx = http("GET", f"{c.stack.api}/api/sessions/{c.stack.state()['session']['id']}/context")
    expect(ctx["summary"] and ctx["summary"]["covers"] >= 4, f"summary not stored: {ctx['summary']}")
    expect(pg.get_by_test_id("context-chip").inner_text().count("Σ") == 1, "the chip should mark a summarised conversation")
    n = len(c.stack.ollama_requests())
    send(pg, "And once more")
    pg.get_by_text("Hello from fake ollama").nth(5).wait_for(timeout=30000)
    req = c.stack.ollama_requests()[n]
    expect("Conversation so far" in req[0]["content"], "the model was not given the summary")
    texts = " ".join(m["content"] for m in req[1:])
    expect("Say hello number 0" not in texts and "And once more" in texts, "summarised messages must not be sent again")


@case("gui", "/memory opens the editor; edits are saved to the file")
def gui_memory_dialog(c):
    pg = c.page
    box = pg.locator("textarea").first
    box.fill("/memory")
    box.press("Enter")
    pg.wait_for_selector("[data-testid=memory-dialog]")
    ta = pg.get_by_test_id("memory-text")
    try:                                                                            # the dialog opens first and the note is fetched after: wait for it, do not race it
        pg.wait_for_function("() => (document.querySelector('[data-testid=memory-text]') || {}).value?.includes('pytest -q')", timeout=10000)
    except Exception:
        pass
    expect("pytest -q" in ta.input_value(), "the editor does not show the saved note")
    ta.fill(ta.input_value() + "\n- The UI is React\n")
    pg.get_by_test_id("memory-save").click()
    pg.wait_for_timeout(800)
    expect("The UI is React" in (c.stack.project_dir / ".zeus" / "memory.md").read_text(), "edit not saved")
    pg.keyboard.press("Escape")


@case("gui", "Commands open the interface: /best opens the benchmarks, /help lists the commands")
def gui_command_actions(c):
    pg = c.page
    box = pg.locator("textarea").first
    box.fill("/help")
    box.press("Enter")
    pg.get_by_text("Commands").last.wait_for()
    expect(pg.locator("[data-testid=local-card] code:has-text('/compact')").count() >= 1, "/help does not list /compact")
    box.fill("/best")
    box.press("Enter")
    pg.wait_for_selector("[data-testid=arena-panel]", timeout=30000)
    pg.keyboard.press("Escape")
    box.fill("/frobnicate")
    box.press("Enter")
    pg.get_by_text("Unknown command /frobnicate").first.wait_for()


@case("gui", "Models window: Best for your hardware shows this machine, Arena scores per activity and every quantization")
def gui_arena(c):
    pg = c.page
    pg.get_by_role("button", name="Settings").first.click()
    pg.get_by_test_id("settings-item-models").click()
    pg.get_by_test_id("row-arena").click()
    pg.wait_for_selector("[data-testid=arena-panel]")
    pg.wait_for_selector("[data-testid=arena-hardware]", timeout=30000)
    expect("system RAM" in pg.inner_text("[data-testid=arena-hardware]"), "hardware card does not describe the machine")
    for tab in ("code", "agentcode", "chat", "vision"):
        expect(pg.get_by_test_id(f"arena-tab-{tab}").count() == 1, f"missing the {tab} tab")
    pg.get_by_test_id("arena-tab-code").click()
    pg.get_by_label("Only what runs here").uncheck()
    rows = pg.locator("[data-testid^=arena-row-]")
    expect(rows.count() >= 20, f"too few ranked models: {rows.count()}")
    expect("Arena" in pg.inner_text("[data-testid=arena-attribution]") and "CC BY 4.0" in pg.inner_text("[data-testid=arena-attribution]"), "attribution missing")
    # a model with a known size explains itself: quantization table with sizes, where it runs and quality loss
    sized = pg.locator("[data-testid^=arena-row-]:has-text('B')").first
    sized.locator("button").first.click()
    pg.wait_for_selector("[data-testid=quant-table]", timeout=20000)
    q = pg.inner_text("[data-testid=quant-table]")
    expect("Q4_K_M" in q and "Q8_0" in q and "perplexity" in q or "full" in q, f"quantization table incomplete: {q[:200]}")
    expect(not c.page_errors, f"JavaScript errors: {c.page_errors}")
    pg.keyboard.press("Escape")


@case("gui", "The GUI records where you are in ~/.zeus/state.json")
def gui_state(c):
    st = c.stack.state()
    expect(st.get("client") == "gui", f"client should be gui: {st}")
    expect(st.get("model") == "fake-coder:1b" and "engine" not in st, f"the model should be recorded (there is no engine to record): {st}")
    expect(st.get("project", {}).get("path") == str(c.stack.project_dir), "project not recorded")
    expect(st.get("session", {}).get("id"), "session not recorded")
    expect((c.stack.home / "state.json").stat().st_mode & 0o777 == 0o600, "state.json must be private (0600)")
    expect(not c.page_errors, f"JavaScript errors in the page: {c.page_errors}")


# ------------------------------------------------------------------ CLI
@case("cli", "zeus --cli --help lists --continue and no --engine; --version works")
def cli_help(c):
    run = lambda *a: subprocess.run([backend_python(), "-m", "app.cli", *a], cwd=BACKEND, env=c.stack.env, capture_output=True, text=True, timeout=60)  # noqa: E731
    h = run("--help")
    expect(h.returncode == 0 and "--continue" in h.stdout and "--engine" not in h.stdout and "llama.cpp" not in h.stdout.lower(), h.stdout + h.stderr)
    v = run("--version")
    expect("Zeus-Agent" in v.stdout + v.stderr, "no version output")


@case("cli", "--continue resumes the GUI conversation: model and history")
def cli_continue(c):
    if c.stack.state().get("client") != "gui":
        raise Skip("needs the GUI cases to have run first (they create the conversation that is resumed)")
    t = c.term = Term(c.stack, ["--continue"])
    expect(t.wait_for("resumed", 40), "no 'resumed' line:\n" + t.screen())
    s = t.screen(6000)
    expect("from the desktop app" in s and "fake-coder:1b" in s, "resume line is missing the GUI's model:\n" + s)
    expect("Hello from fake ollama" in s, "the GUI conversation was not replayed:\n" + s)
    expect("powered by Ollama" in s, "banner should name Ollama")


@case("cli", "The resumed conversation continues with the same model")
def cli_continue_chat(c):
    if c.term is None:
        raise Skip("needs the resumed conversation")
    t = c.term
    t.buf = ""
    t.send("Say hello again")
    expect(t.wait_for("Hello from fake ollama", 60), "no answer from Ollama:\n" + t.screen())
    t.pump(1.5)
    t.close()


@case("cli", "A new terminal conversation starts on the chosen model and answers")
def cli_ollama(c):
    t = c.term = Term(c.stack, ["--model", "fake-coder:1b", str(c.stack.project_dir)])
    expect(t.wait_for("Ask Zeus-Agent", 40), "prompt never appeared:\n" + t.screen())
    t.buf = ""
    t.send("Say hello")
    expect(t.wait_for("Hello from fake ollama", 60), "no answer from Ollama:\n" + t.screen())
    t.pump(1.5)
    t.close()
    st = c.stack.state()
    expect(st.get("client") == "cli" and st.get("model") == "fake-coder:1b", f"the terminal must record its own state: {st}")


@case("cli", "/best coding ranks models by Arena votes and judges them against this machine")
def cli_best(c):
    t = c.term = Term(c.stack, ["--model", "fake-coder:1b", str(c.stack.project_dir)])
    expect(t.wait_for("Ask Zeus-Agent", 40), "prompt never appeared:\n" + t.screen())
    t.buf = ""
    t.send("/best coding all")
    expect(t.wait_for("Your computer:", 30) and t.wait_for("CC BY 4.0", 10), "no ranking printed:\n" + t.screen())
    s = t.buf
    expect("Rank" in s and "Score" in s and "On your computer" in s and "#" in s, "ranking table missing:\n" + s[-1500:])
    t.close()


@case("cli", "/remember, /memory, /context and /compact work in the terminal and share the project memory with the GUI")
def cli_memory(c):
    t = c.term = Term(c.stack, ["--model", "fake-coder:1b", str(c.stack.project_dir)])
    expect(t.wait_for("Ask Zeus-Agent", 40), "prompt never appeared:\n" + t.screen())
    t.buf = ""
    t.send("/memory")                                            # the GUI cases saved a note: the terminal sees the same file
    expect(t.wait_for("Project memory", 20) and t.wait_for("pytest -q", 5), "the GUI's memory is not visible in the terminal:\n" + t.screen())
    t.buf = ""
    t.send("/remember The CLI can write memory too")
    expect(t.wait_for("saved to project memory", 20), "no confirmation:\n" + t.screen())
    expect("The CLI can write memory too" in (c.stack.project_dir / ".zeus" / "memory.md").read_text(), "the note is not in the shared file")
    t.buf = ""
    t.send("Say hello")
    expect(t.wait_for("Hello from fake ollama", 60), "no answer:\n" + t.screen())
    t.buf = ""
    t.send("/context")
    expect(t.wait_for("summarised automatically", 20) and "%" in t.buf, "no context view:\n" + t.screen())
    t.buf = ""
    t.send("/compact")
    expect(t.wait_for("Nothing to compact", 30), "a one-turn conversation must not be compacted:\n" + t.screen())
    t.close()
    sent = c.stack.ollama_requests()[-1][0]["content"]
    expect("The CLI can write memory too" in sent and "Tests run with .venv/bin/pytest -q" in sent, "the model did not receive the shared project memory")


@case("cli", "--print runs one prompt non-interactively")
def cli_print(c):
    r = subprocess.run([backend_python(), "-m", "app.cli", "--model", "fake-coder:1b", "-p", "Say hello", str(c.stack.project_dir)],
                       cwd=BACKEND, env=c.stack.env, capture_output=True, text=True, timeout=120)
    out = strip_ansi(r.stdout + r.stderr)
    expect(r.returncode == 0 and "Hello from fake ollama" in out, f"exit {r.returncode}:\n{out[-1500:]}")


# ------------------------------------------------------------------ hand-over
@case("cli", "The terminal's state is what the desktop app would resume (/api/state)")
def handover(c):
    d = http("GET", f"{c.stack.api}/api/state")
    res = d.get("resolved") or {}
    expect(res.get("session") and res.get("project"), f"state does not resolve to a session: {d}")
    expect(d["state"].get("client") in ("cli", "gui"), "client missing")
    time.sleep(0.1)


# ------------------------------------------------------------------ destructive: runs last
@case("final", "Reset: the dialog previews what is removed, needs the word RESET, then leaves a fresh installation and keeps the user's files")
def gui_reset(c):
    pg = c.page
    st = c.stack
    enter(pg, st.ui)
    expect((st.project_dir / ".zeus").exists() and (st.home / "state.json").exists(), "the earlier cases should have left Zeus-Agent data behind")
    (st.project_dir / "mine.txt").write_text("my own file")
    box = pg.locator("textarea").first
    pg.mouse.move(400, 600)                                                            # a resting pointer where the slash menu opens must not change what Enter picks
    box.fill("/reset")
    pg.wait_for_selector("[data-testid=slash-reset]", timeout=5000)
    pg.wait_for_timeout(200)
    box.press("Enter")
    pg.wait_for_selector("[data-testid=reset-dialog]", timeout=20000)
    pg.wait_for_selector("[data-testid=reset-item-conversations]", timeout=20000)
    ids = pg.locator("[data-testid^=reset-item-]").evaluate_all("els => els.map(e => e.getAttribute('data-testid').replace('reset-item-', ''))")
    expect(ids == ["conversations", "project_data", "home", "logs"], f"unexpected items: {ids}")
    checked = pg.locator("[data-testid^=reset-item-] input[type=checkbox]").evaluate_all("els => els.map(e => e.checked)")
    expect(checked == [True, True, True, True], f"every item is chosen by default: {checked}")
    expect("Never touched" in pg.inner_text("[data-testid=reset-keeps]") and "Ollama" in pg.inner_text("[data-testid=reset-keeps]"), "what is kept is not listed")
    run = pg.get_by_test_id("reset-run")
    expect(run.is_disabled(), "the button must be disabled before the confirmation word is typed")
    pg.get_by_test_id("reset-word").fill("reset")
    expect(run.is_disabled(), "a lowercase 'reset' must not confirm")
    pg.get_by_test_id("reset-word").fill("RESET")
    expect(run.is_enabled(), "typing RESET should enable the button")
    pg.get_by_test_id("reset-item-conversations").locator("input").uncheck()
    pg.get_by_test_id("reset-item-conversations").locator("input").check()
    expect((st.project_dir / ".zeus").exists(), "opening and confirming the dialog must not remove anything by itself")
    run.click()
    pg.wait_for_selector("[data-testid=reset-done]", timeout=30000)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)                    # the page reloads itself, onto the start page
    expect(http("GET", f"{st.api}/api/projects") == [], "projects should be gone")
    expect(not (st.project_dir / ".zeus").exists() and not (st.home / "state.json").exists(), "history and the state pointer should be gone")
    expect((st.project_dir / "mine.txt").read_text() == "my own file", "a project's own files must never be touched")
    expect(http("GET", f"{st.api}/api/settings")["default_model"] in (None, ""), "settings should be back to defaults")
    pg.get_by_test_id("welcome-empty").wait_for(timeout=20000)                      # the app looks like a first run: no recent projects
    expect(pg.get_by_test_id("recent-project").count() == 0, "no project should be listed after a reset")
    p = http("POST", f"{st.api}/api/projects", {"path": str(st.project_dir)})
    expect(p["id"] == 1, f"a reset installation numbers from 1 again: {p}")
    pg.reload()
    pg.get_by_test_id("recent-project").first.wait_for(timeout=20000)               # and the folder shows up in Recent again
    # a new project asks for its model settings right away, then starts its first conversation with them
    pg.get_by_test_id("welcome-new-project").click()
    pg.get_by_label("Project name").fill("fresh")
    pg.get_by_role("button", name="Create project").click()
    pg.wait_for_selector("[data-testid=chat-setup]", timeout=20000)
    pick(pg, "Chat model", "fake-coder")
    pg.get_by_test_id("chat-setup-start").click()
    pg.wait_for_selector("[data-testid=model-load-status]", timeout=30000)
    made = [x for x in http("GET", f"{st.api}/api/sessions") if x["model"] == "fake-coder:1b"]
    fresh = [x for x in http("GET", f"{st.api}/api/projects") if x["name"] == "fresh"]
    expect(len(made) == 1 and len(fresh) == 1 and made[0]["project_id"] == fresh[0]["id"] and Path(fresh[0]["path"]).is_dir(), f"the new project should hold its first conversation with the chosen model: {made} {fresh}")
    expect(not c.page_errors, f"JavaScript errors: {c.page_errors}")
