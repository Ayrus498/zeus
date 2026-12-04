"""The end-to-end cases. GUI cases drive the real built UI in Chromium; CLI cases drive the real terminal app through a pseudo-terminal.
They run in order and share one stack, so the last cases prove that the desktop app and the terminal app hand a conversation to each other."""
from __future__ import annotations

import json
import shutil
import re
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from framework import Skip, case, expect
from harness import BACKEND, backend_python, free_port, http, strip_ansi
from terminal import Term

def model_btn(page):
    return page.get_by_role("button", name="Model").first


def orch_project(st, name: str) -> dict:
    """An Orchestrator project: made inside a folder of the test's choosing, apart from the normal projects."""
    ws = st.tmp / "orch-workspace"
    ws.mkdir(exist_ok=True)
    return http("POST", f"{st.api}/api/orchestrator/projects", {"name": name, "parent": str(ws)})["project"]


def drag_card(page, n: int, column: str):
    """Drag a board card by its title (the buttons on a card are not draggable) onto a column."""
    a, z = page.get_by_test_id(f"orch-card-{n}").bounding_box(), page.get_by_test_id(f"orch-col-{column}").bounding_box()
    page.mouse.move(a["x"] + a["width"] / 2, a["y"] + 12)
    page.mouse.down()
    page.mouse.move(a["x"] + a["width"] / 2 + 10, a["y"] + 20, steps=3)
    page.mouse.move(z["x"] + z["width"] / 2, z["y"] + 80, steps=12)
    page.mouse.up()


def pick_permission(page, option: str):
    """The Orchestrator's permission dropdown (its button is named after the level it shows)."""
    page.locator("[data-testid=orch-permissions-label] button").first.click()
    page.get_by_role("option", name=re.compile(option)).first.click()
    page.wait_for_timeout(400)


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
    expect("fake-coder" in win.get_by_test_id("usage-models").inner_text() and "response" in win.get_by_test_id("usage-models").inner_text(), "the conversation says which model generated it")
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
    expect(any("fake-coder" in t for t in win.get_by_test_id("usage-all-models").all_inner_texts()), "and each conversation names the model that generated it")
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
    pg.get_by_test_id("orch-sidebar").get_by_test_id("settings-menu").count() == 0 or expect(False, "the settings menu starts closed")
    pg.get_by_test_id("orch-sidebar").get_by_role("button", name="Settings").click()   # the Settings button at the bottom of the left panel, as in the chat
    expect(pg.get_by_test_id("settings-item-models").is_visible(), "the Settings menu opens from the Orchestrator's left panel")
    pg.keyboard.press("Escape")
    pg.get_by_test_id("orch-project").filter(has_text="calcservice").click()
    pg.get_by_test_id("orch-intro").wait_for(timeout=10000)
    pg.get_by_test_id("switch-to-chat").click()                                        # Switch: to the chat and back, nothing is closed
    pg.get_by_test_id("switch-to-orchestrator").wait_for(timeout=10000)
    pg.get_by_test_id("switch-to-orchestrator").click()
    pg.get_by_test_id("orch-intro").wait_for(timeout=10000)
    expect(pg.get_by_test_id("orch-project").filter(has_text="calcservice").get_attribute("data-active") == "true", "the project that was open is still open after switching to the chat and back")
    pg.get_by_test_id("orch-tab-settings").click()
    chip = pg.get_by_test_id("orch-sandbox-chip")
    expect(chip.is_visible() and chip.get_attribute("data-state") in ("on", "broken"), "the header carries a hint that the commands run in a sandbox")
    expect("sandbox" in (chip.get_attribute("title") or "").lower(), "with what it means in its tooltip")
    expect(pg.get_by_test_id("orch-sandbox").is_visible() and "isolated sandbox" in pg.get_by_test_id("orch-sandbox").inner_text(), "and Settings explains it and has the switch")
    pg.get_by_test_id("orch-skills-toggle").click()                                     # the skills the phases use, in the left panel
    pg.get_by_test_id("orch-skills-tab").wait_for(timeout=10000)
    expect(pg.get_by_test_id("skills-panel").is_visible() and pg.get_by_test_id("orch-tab-skills").count() == 0, "the Skills are in the left panel, not a tab of the right pane")
    pg.get_by_test_id("orch-tab-settings").click()
    opts = pg.get_by_test_id("orch-model-coding").locator("option").all_inner_texts()
    expect(opts and not any("default" in o.lower() for o in opts) and sum("(recommended)" in o for o in opts) == 1, f"no 'default' to pick: the models, one of them marked recommended: {opts}")
    expect(pg.get_by_test_id("orch-why-coding").inner_text().startswith("Recommended:"), "and it says why that one is recommended")
    pg.get_by_test_id("orch-model-coding").select_option("fake-coder:1b")
    pg.get_by_test_id("orch-test-command").fill(f"{backend_python()} -m pytest -q tests")
    pg.get_by_test_id("orch-test-command").blur()
    expect(pg.locator("[data-testid^=orch-stage-]").count() == 0 and pg.get_by_test_id("orch-rail").count() == 0 and pg.get_by_test_id("orch-pipeline-empty").is_visible(), "before a request nothing of the pipeline is drawn: no phases yet")
    expect(pg.get_by_test_id("orch-intro-phases").is_visible() and pg.get_by_test_id("orch-example").count() >= 3, "the intro says what is coming and offers ideas")
    pg.get_by_test_id("orch-example").first.click()                                       # an idea fills the prompt box
    pg.wait_for_function("() => (document.querySelector('[data-testid=orch-input]')?.value || '').length > 10", timeout=5000)      # an example fills the box
    pg.wait_for_timeout(800)                                                            # (the settings are being saved: the box ignores Enter meanwhile)
    box = pg.get_by_test_id("orch-input")
    box.fill("A small calculator service with add and subtract")
    box.press("Enter")                                                                  # the request starts the requirements stage
    pg.get_by_test_id("orch-rail").wait_for(timeout=15000)                              # and now the phases appear
    expect(pg.locator("[data-testid^=orch-rail-]").count() == 7 and pg.get_by_test_id("orch-intro").count() == 0, "seven phases in the rail, the intro is gone")
    pg.get_by_test_id("orch-fold-2").click()                                            # a phase that cannot start yet says why
    expect(pg.get_by_test_id("orch-run-2").is_disabled(), "stage 2 cannot start before stage 1 is approved")
    expect("Approve Requirements" in pg.get_by_test_id("orch-blocked-2").inner_text(), "and it says why")
    for n in range(1, 4):                                                               # approving a stage starts the next one by itself (no click on Run)
        pg.wait_for_selector(f"[data-testid=orch-stage-{n}][data-status=review]", timeout=60000)
        pg.get_by_test_id(f"orch-stage-{n}").locator("header").click()
        pg.get_by_test_id("orch-tab-document").click()                                  # (selecting a phase leaves the pipeline monitor on screen: the document is a tab)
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
    tabs = pg.locator("[data-testid=orch-right] [role=tab]").evaluate_all("els => els.map(e => e.dataset.testid)")
    expect("orch-tab-run" in tabs and "orch-tab-timeline" not in tabs and "orch-tab-report" not in tabs, f"the timeline and the report are one tab: {tabs}")
    pg.get_by_test_id("orch-tab-plan").click()                                         # the plan the planning phases wrote: requirement FR-1 (the fake model writes one) with its test case
    pg.get_by_test_id("orch-plan-row-FR-1").wait_for(timeout=10000)
    expect("TC-1" in pg.get_by_test_id("orch-plan-cases-FR-1").inner_text() and pg.get_by_test_id("orch-plan-gaps").count() == 0, "the Plan tab lists FR-1 with its planned test case and no gaps")
    expect(pg.get_by_test_id("orch-plan-section").count() == 1 and pg.get_by_test_id("orch-events-section").count() == 1, "the Plan tab holds the plan on top and the events below")
    ptop, etop = pg.get_by_test_id("orch-plan-section").bounding_box()["y"], pg.get_by_test_id("orch-events-section").bounding_box()["y"]
    expect(ptop < etop, "the plan is above the events")
    pg.get_by_test_id("orch-event").first.wait_for(timeout=10000)
    expect(pg.get_by_test_id("orch-event").count() > 10, "the Events tab lists what happened")
    pg.get_by_test_id("orch-events-filter-steps").click()
    pg.wait_for_function("() => { const n = [...document.querySelectorAll('[data-testid=orch-event]')].map(e => e.dataset.name); return n.length > 0 && n.every(x => ['tool.start','tool.result','command.end','file.changed'].includes(x)); }", timeout=10000)   # (the list reloads: the old one stays until the filtered page arrives)
    expect(all(n in ("tool.start", "tool.result", "command.end", "file.changed") for n in pg.get_by_test_id("orch-event").evaluate_all("els => els.map(e => e.dataset.name)")), "the Steps filter shows only steps")
    pg.get_by_test_id("orch-event").first.click()
    expect(pg.get_by_test_id("orch-event-raw").count() == 1, "an event opens to its raw record")
    pg.get_by_test_id("orch-tab-files").click()                                        # History is in the Files tab's second panel, next to File and Changes
    pg.get_by_test_id("orch-file-tab-history").click()
    pg.get_by_test_id("orch-history-step").first.wait_for(timeout=10000)
    expect(pg.get_by_test_id("orch-history-step").count() >= 5 and pg.get_by_test_id("orch-history-now").count() == 1, "History lists the written files, the newest one marked as now")
    pg.get_by_test_id("orch-tab-run").click()
    pg.get_by_test_id("orch-process-5").wait_for(timeout=10000)                        # the models and context of each phase, from the event log
    expect(pg.get_by_test_id("orch-process-models-5").inner_text().strip() != "" and pg.get_by_test_id("orch-process-models-5").inner_text() != "no model", "the Run tab names the model that answered the implementation phase")
    pg.get_by_test_id("orch-process-fixes-7").wait_for(timeout=10000)                  # Verification repaired a failing test: its fix round is shown
    expect("Fix round 1 of" in pg.get_by_test_id("orch-process-fixes-7").inner_text(), "the process section counts Verification's repair round")
    pg.get_by_test_id("orch-repair").first.wait_for(timeout=10000)
    expect(pg.get_by_test_id("orch-tests").count() == 2 and "failed" in pg.get_by_test_id("orch-tests").first.inner_text(), "the failing test run and the repair appear on the timeline")
    expect(pg.get_by_test_id("orch-tl-stage-7").get_attribute("data-status") == "approved", "stage 7 is approved on the timeline")
    pg.get_by_test_id("orch-tl-toggle-7").click()                                      # the arrow on the stage box: minimize
    expect(pg.get_by_test_id("orch-tl-stage-7").get_attribute("data-open") == "false" and pg.get_by_test_id("orch-tl-body-7").count() == 0, "a stage box minimizes with its arrow")
    pg.get_by_test_id("orch-tl-toggle-7").click()                                      # and drops open again
    expect(pg.get_by_test_id("orch-tl-body-7").count() == 1, "the stage drops open again")
    rb, tb = pg.get_by_test_id("orch-report-section").bounding_box(), pg.get_by_test_id("orch-timeline-section").bounding_box()
    expect(rb["y"] < tb["y"], "the report data is on top and the timeline below it")
    pg.get_by_test_id("orch-timeline-maximize").click()                                      # the timeline in a big window
    pg.wait_for_selector("[data-testid=orch-timeline-section][data-maximized=true]", timeout=5000)
    big = pg.get_by_test_id("orch-timeline-section").bounding_box()
    expect(big["width"] > 800 and big["height"] > 400, f"the maximized timeline is big: {big}")
    pg.keyboard.press("Escape")
    pg.wait_for_selector("[data-testid=orch-timeline-section][data-maximized=false]", timeout=5000)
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

    pg.get_by_test_id("orch-input").fill("fix the rounding bug in add")
    pg.get_by_test_id("orch-input").press("Enter")
    for _ in range(1200):                                                               # the change started the phases by itself (nobody pressed Run) and, with Auto proceed on, ran through again
        v = http("GET", f"{st.api}/api/orchestrator/{proj['id']}")
        if "fix the rounding bug" in ((work / "docs" / "05-coding-notes.md").read_text() if (work / "docs" / "05-coding-notes.md").exists() else "") and not v["running"] and all(x["status"] == "approved" for x in v["stages"]):
            break
        time.sleep(0.25)
    else:
        expect(False, f"the change request should have run by itself: {[x['status'] for x in v['stages']]}")
    expect("fix the rounding bug" in (work / "docs" / "05-coding-notes.md").read_text(), "the agent replaced the existing document when it created it again (no failure on a file that exists)")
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
    editable = pg.get_by_test_id("orch-doc").get_attribute("readonly") is None
    pg.get_by_test_id("orch-stage-2").wait_for(timeout=5000)
    expect(editable and pg.get_by_test_id("orch-stage-2").get_attribute("aria-current") == "true", "a stage's document opens editable and selects its stage")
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
    expect(pg.get_by_test_id("orch-workspace").count() == 0, "there are no workspace folders to set up first")
    pg.get_by_test_id("orch-new-project").click()                                      # (the native folder picker cannot be driven: the location is typed)
    pg.get_by_test_id("orch-new-name").fill("stayproj")
    pg.get_by_test_id("orch-new-parent").fill(str(ws))
    expect(str(ws) in pg.get_by_test_id("orch-new-path").inner_text(), "the dialog shows where the folder is made")
    pg.get_by_test_id("orch-new-create").click()
    pg.get_by_test_id("orch-project").filter(has_text="stayproj").wait_for(timeout=15000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-project][data-active=true]')?.innerText.includes('stayproj')", timeout=10000)
    expect((ws / "stayproj").is_dir(), "the folder is made where it was asked")
    expect(pg.get_by_test_id("orch-title").is_visible() and pg.get_by_test_id("model-load-status").count() == 0 and pg.get_by_test_id("chat-setup").count() == 0,
           "the new project is selected in the Orchestrator, not opened as a chat")
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-project-line]')?.innerText.includes('stayproj')", timeout=10000)      # and the pipeline shows it


@case("gui", "Orchestrator projects and normal projects are kept apart; any normal project can become an Orchestrator project and go back")
def gui_orchestrator_kinds(c):
    pg, st = c.page, c.stack
    ws = st.tmp / "orch-workspace"
    ws.mkdir(exist_ok=True)
    inside, outside = ws / "chatinside", st.tmp / "chatoutside"
    inside.mkdir(exist_ok=True)
    outside.mkdir(exist_ok=True)
    http("POST", f"{st.api}/api/projects", {"path": str(inside)})
    http("POST", f"{st.api}/api/projects", {"path": str(outside)})
    http("POST", f"{st.api}/api/orchestrator/projects", {"name": "pipeonly", "parent": str(ws)})
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("recent-project").first.wait_for(timeout=15000)
    recent = pg.get_by_test_id("recent-project").all_inner_texts()
    expect(any("chatinside" in t for t in recent) and not any("pipeonly" in t for t in recent), f"the start page lists normal projects only: {recent}")
    pg.get_by_test_id("recent-project").filter(has_text="chatinside").click()          # the chat sidebar: any project can become an Orchestrator project
    pg.get_by_test_id("go-welcome").wait_for(timeout=30000)
    row = pg.locator("div.group").filter(has_text="chatinside").first
    row.hover()
    expect(row.get_by_test_id("make-orchestrator").count() == 1, "a project offers Make Orchestrator project")
    expect(pg.locator("div.group").filter(has_text="chatoutside").first.get_by_test_id("make-orchestrator").count() == 1, "so does one from any other location")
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


@case("gui", "Orchestrator: a permission question that waits is flagged everywhere and can be answered from either layout")
def gui_orchestrator_permission_marker(c):
    pg, st = c.page, c.stack
    proj = orch_project(st, "askproj")
    http("PUT", f"{st.api}/api/projects/{proj['id']}/permissions", {"mode": "approval", "custom": {}})        # every write asks
    http("PUT", f"{st.api}/api/orchestrator/{proj['id']}/setup", {"request": "A tiny library", "models": {"coding": "fake-coder:1b"}})
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    row = pg.get_by_test_id("orch-project").filter(has_text="askproj")
    row.click()
    pg.get_by_test_id("orch-run-1").click()
    pg.get_by_test_id("orch-ask").wait_for(timeout=30000)
    expect("create_file" in pg.get_by_test_id("orch-ask").inner_text(), "the question names what the agent wants to do")
    conv, pipe = pg.get_by_test_id("orch-conversation-division"), pg.get_by_test_id("orch-pipeline-division")
    expect(conv.get_by_test_id("orch-ask").count() == 1, "the question is inside the conversation division, above the prompt box")
    cb, pb, ab = conv.bounding_box(), pipe.bounding_box(), pg.get_by_test_id("orch-ask").bounding_box()
    expect(abs(cb["y"] - pb["y"]) <= 1 and abs(cb["height"] - pb["height"]) <= 1, f"the pipeline panel is not pushed down by the question: {cb} {pb}")
    expect(ab["x"] + ab["width"] <= pb["x"] + 2 and ab["y"] + ab["height"] <= cb["y"] + cb["height"] + 1, "the question stays within the conversation division")
    expect(row.get_by_test_id("orch-pending-badge").count() == 1, "the project row carries the yellow marker")
    expect("permission" in pg.get_by_test_id("orch-permission-chip").inner_text(), "the header says a permission is needed")
    pg.get_by_test_id("orch-studio-badge").wait_for(timeout=10000)
    pg.get_by_test_id("orch-layout-board").click()                                     # the board used to hide the question: it is shown above both layouts now
    expect(pg.get_by_test_id("orch-ask").is_visible() and pg.get_by_test_id("orch-board").is_visible(), "the question is visible over the board")
    pg.get_by_test_id("orch-studio-button").click()
    pg.wait_for_function("() => [...document.querySelectorAll('[data-testid=studio-card][data-project=askproj] [data-testid=studio-status]')].some(e => e.innerText.includes('Waiting for your permission'))", timeout=15000)
    pg.get_by_test_id("orch-page-pipeline").click()
    pg.get_by_test_id("orch-ask-once").click()                                          # answering clears it
    pg.get_by_test_id("orch-ask").wait_for(state="detached", timeout=15000)
    pg.get_by_test_id("orch-layout-pipeline").click()
    perms = lambda: http("GET", f"{st.api}/api/projects/{proj['id']}/permissions")        # noqa: E731
    pick_permission(pg, "Allow file read and write")                                   # the permission level, next to Auto proceed
    for _ in range(30):
        if perms()["policy"].get("create_file") == "allow":
            break
        time.sleep(0.2)
    p = perms()["policy"]
    expect(p["create_file"] == "allow" and p["edit_file"] == "allow" and p["run_command"] == "ask" and p["delete_file"] == "ask", f"files allowed, commands still ask: {p}")
    pick_permission(pg, "Allow files and commands")
    for _ in range(30):
        if perms()["mode"] == "trusted":
            break
        time.sleep(0.2)
    expect(perms()["mode"] == "trusted", "files and commands is the trusted mode")
    pick_permission(pg, "Allow everything")                                            # asks for a second look first
    pg.get_by_test_id("confirm-ok").click()
    for _ in range(30):
        if perms()["policy"].get("delete_file") == "allow":
            break
        time.sleep(0.2)
    expect(all(v == "allow" for v in perms()["policy"].values()), f"everything is allowed: {perms()['policy']}")
    pick_permission(pg, "Ask for everything")
    for _ in range(30):
        if perms()["mode"] == "approval":
            break
        time.sleep(0.2)
    expect(perms()["mode"] == "approval", "back to asking for everything")
    pick_permission(pg, "Custom")                                                      # the per-operation dialog
    pg.get_by_test_id("orch-custom-permissions").wait_for(timeout=5000)
    pg.get_by_test_id("orch-perm-save").click()


@case("gui", "Orchestrator studio: projects in different places, several pipelines in a project, every agent, log and flow in one place")
def gui_orchestrator_studio(c):
    pg, st = c.page, c.stack
    ws1, ws2 = st.tmp / "orch-workspace", st.tmp / "orch-workspace-2"                  # two different places
    ws1.mkdir(exist_ok=True)
    ws2.mkdir(exist_ok=True)
    a = http("POST", f"{st.api}/api/orchestrator/projects", {"name": "studio-a", "parent": str(ws1)})["project"]
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from app.orchestrator.state import Store, add_pipeline                            # what the Orchestrator does when it starts a child (there is no API for a person to do it)
    child = add_pipeline(a["path"], "Export feature", parent="main")
    cs = Store(a["path"], child["id"]).load()
    cs.update(parent={"pipeline": "main", "request": "r1"}, write_set=["src/export/"])
    Store(a["path"], child["id"]).save(cs)
    b = http("POST", f"{st.api}/api/orchestrator/projects", {"name": "studio-b", "parent": str(ws2)})["project"]
    for pr in (a, b):
        http("PUT", f"{st.api}/api/projects/{pr['id']}/permissions", {"mode": "trusted", "custom": {}})
        http("PUT", f"{st.api}/api/orchestrator/{pr['id']}/setup", {"request": f"build {pr['name']}", "models": {"coding": "fake-coder:1b"}})
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-sidebar").wait_for(timeout=15000)
    pg.get_by_test_id("orch-project").filter(has_text="studio-a").click()                # a pipeline the Orchestrator started in studio-a (made on disk the way it does it): there is no button to make one
    expect(pg.get_by_test_id("orch-new-pipeline").count() == 0, "there is no New pipeline button: only the Orchestrator starts a pipeline")
    pg.locator("[data-testid=orch-pipeline][data-pipeline=export-feature]").click()
    pg.get_by_test_id("orch-parent-banner").wait_for(timeout=10000)
    expect("Started by the Orchestrator" in pg.get_by_test_id("orch-parent-banner").inner_text() and pg.get_by_test_id("orch-child-tag").count() >= 1, "the pipeline panel says it was started by the Orchestrator")
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-project-line]')?.innerText.includes('Export feature')", timeout=10000)
    pg.get_by_test_id("orch-input").fill("Add a CSV export")                             # the request of this pipeline starts its stage 1
    pg.get_by_test_id("orch-input").press("Enter")
    pg.wait_for_selector("[data-testid=orch-stage-1][data-status=review]", timeout=60000)
    expect((Path(a["path"]) / "docs" / "export-feature" / "01-srs.md").exists() and not (Path(a["path"]) / "docs" / "01-srs.md").exists(), "the second pipeline writes in its own docs folder")
    pg.locator("[data-testid=orch-pipeline][data-pipeline=main]").first.click()          # the main pipeline of the same project is separate: it has not started
    pg.wait_for_selector("[data-testid=orch-stage-1][data-status=pending]", timeout=10000)
    http("POST", f"{st.api}/api/orchestrator/{b['id']}/stages/1/run", {"feedback": ""})  # and another project in the other place runs too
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
    expect({"studio-a/main", "studio-a/export-feature", "studio-b/main"} <= set(cards), f"the studio lists every pipeline of every project: {cards}")
    expect(pg.get_by_test_id("studio-project").count() >= 2, "grouped by project")
    expect(pg.get_by_test_id("studio-project-badge").count() >= 1, "the project group says something waits to be approved")
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-studio-badge]')", timeout=10000)   # (the sidebar polls every 4 s)
    expect(pg.get_by_test_id("orch-studio-badge").count() == 1, "the Studio button carries the marker too")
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
    pg.wait_for_function("() => [...document.querySelectorAll('[data-testid=studio-log-item]')].some(e => e.innerText.includes('requirements analyst started working on Requirements'))", timeout=15000)
    pg.get_by_test_id("studio-log-filter").select_option(index=1)
    expect(pg.get_by_test_id("studio-log-item").count() >= 1, "the log can be filtered to one pipeline")

    http("POST", f"{st.api}/api/orchestrator/{b['id']}/stages/1/approve", {})            # an agent working shows up under "Agents at work"
    pg.wait_for_function("() => document.querySelector('[data-testid=studio-tile-running]')?.innerText.startsWith('1') || document.querySelector('[data-testid=studio-agent]') || document.querySelector('[data-testid=studio-tile-waiting]')", timeout=20000)
    card.get_by_test_id("studio-open").click()                                           # Open goes to that pipeline
    pg.get_by_test_id("orch-stream").wait_for(timeout=10000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-project-line]')?.innerText.includes('studio-b')", timeout=10000)
    expect(pg.get_by_test_id("orch-studio").count() == 0, "back in the pipeline view")


@case("gui", "Orchestrator: a project under the workspace can be deleted with its trash icon (the folder only when asked)")
def gui_orchestrator_delete_project(c):
    pg, st = c.page, c.stack
    keep, gone, wipe = orch_project(st, "keepdir"), orch_project(st, "forgetme"), orch_project(st, "wipeme")
    for pr in (keep, gone, wipe):
        (Path(pr["path"]) / "note.txt").write_text("mine")
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    row = lambda name: pg.get_by_test_id("orch-project-group").filter(has_text=name)                    # noqa: E731
    row("forgetme").wait_for(timeout=15000)
    row("forgetme").get_by_test_id("orch-project").hover()
    row("forgetme").get_by_test_id("orch-delete-project").click()                                      # forget it: the folder stays
    expect(pg.get_by_test_id("confirm-option").is_visible() and not pg.get_by_test_id("confirm-option-box").is_checked(), "the dialog offers to delete the folder too, off by default")
    pg.get_by_test_id("confirm-ok").click()
    row("forgetme").wait_for(state="detached", timeout=15000)
    expect((Path(gone["path"]) / "note.txt").read_text() == "mine", "the folder and its files are untouched")
    pg.wait_for_timeout(500)
    row("wipeme").get_by_test_id("orch-project").hover()
    row("wipeme").get_by_test_id("orch-delete-project").click()                                        # delete it with its folder
    pg.get_by_test_id("confirm-option-box").check()
    pg.get_by_test_id("confirm-ok").click()
    row("wipeme").wait_for(state="detached", timeout=15000)
    expect(not Path(wipe["path"]).exists(), "the folder was deleted when asked")
    expect(row("keepdir").count() == 1 and (Path(keep["path"]) / "note.txt").exists(), "the other project is untouched")
    pg.reload()                                                                                         # a reload does not bring the forgotten project back
    pg.get_by_test_id("welcome-orchestrator").click()
    row("keepdir").wait_for(timeout=15000)
    expect(row("forgetme").count() == 0, "and it stays gone")
    shutil.rmtree(keep["path"])                                                                          # the folder is deleted in the file manager: the Orchestrator forgets it too, history and all
    pg.reload()
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-empty]') !== null || document.querySelectorAll('[data-testid=orch-project-group]').length === 0", timeout=15000)
    expect(row("keepdir").count() == 0, "a project whose folder was deleted is gone from the list")
    expect(all(x["name"] != "keepdir" for x in http("GET", f"{st.api}/api/projects")), "and from the projects")


@case("gui", "Orchestrator: a running phase can be stopped from the pipeline and then retried")
def gui_orchestrator_stop_and_retry(c):
    pg, st = c.page, c.stack
    proj = orch_project(st, "stopproj")
    http("PUT", f"{st.api}/api/projects/{proj['id']}/permissions", {"mode": "trusted", "custom": {}})
    http("PUT", f"{st.api}/api/orchestrator/{proj['id']}/setup", {"request": "HANG a tiny library", "models": {"coding": "fake-coder:1b", "planning": "fake-coder:1b"}})
    http("POST", f"{st.api}/api/orchestrator/{proj['id']}/stages/1/run", {"feedback": ""})            # the fake model leaves this first request unanswered
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-project").filter(has_text="stopproj").click()
    pg.get_by_test_id("orch-running-bar").wait_for(timeout=20000)
    expect("Requirements" in pg.get_by_test_id("orch-running-bar").inner_text(), "the pipeline says what is running")
    pg.get_by_test_id("orch-stop-1").wait_for(timeout=10000)                                          # a Stop on the phase itself, and one for the pipeline
    pg.get_by_test_id("orch-stop").click()
    pg.wait_for_selector("[data-testid=orch-stage-1][data-status=failed]", timeout=20000)
    expect("You stopped it." in pg.get_by_test_id("orch-reason-1").inner_text(), "a stopped phase says so")
    expect(pg.get_by_test_id("orch-running-bar").count() == 0 and pg.get_by_test_id("orch-stop").count() == 0, "nothing is running any more, so there is no Stop")
    retry = pg.get_by_test_id("orch-run-1")
    pg.wait_for_function("() => { const b = document.querySelector('[data-testid=orch-run-1]'); return b && !b.disabled; }", timeout=10000)          # (the page is still catching up with the stop)
    expect("Retry" in retry.inner_text() and not retry.is_disabled(), "the stopped phase can be retried")
    retry.click()
    pg.wait_for_selector("[data-testid=orch-stage-1][data-status=review]", timeout=60000)             # the second request is answered
    expect(pg.get_by_test_id("orch-reason-1").count() == 0, "and the old reason is gone")


@case("gui", "Orchestrator: each phase has a console that is stored in the project, follows the newest line, and can be scrolled back")
def gui_orchestrator_console(c):
    pg, st = c.page, c.stack
    proj = orch_project(st, "consoleproj")
    http("PUT", f"{st.api}/api/projects/{proj['id']}/permissions", {"mode": "trusted", "custom": {}})
    http("PUT", f"{st.api}/api/orchestrator/{proj['id']}/setup", {"request": "A tiny library", "models": {"coding": "fake-coder:1b", "planning": "fake-coder:1b"}})
    http("POST", f"{st.api}/api/orchestrator/{proj['id']}/stages/1/run", {"feedback": ""})
    work = Path(proj["path"])
    f = work / ".zeus" / "orchestrator" / "console.jsonl"
    for _ in range(120):
        if f.is_file() and "finished" in f.read_text():
            break
        time.sleep(0.25)
    stored = [json.loads(l) for l in f.read_text().splitlines()]
    expect(stored and all(r["stage"] == 1 for r in stored) and any(r["text"].startswith("create_file") for r in stored), f"the run's lines are stored in the project's .zeus folder: {stored[:3]}")
    n = stored[-1]["n"]
    with open(f, "a") as out:                                                                       # a long console: 600 more lines
        for i in range(1, 601):
            out.write(json.dumps({"n": n + i, "t": time.time(), "stage": 1, "kind": "out", "text": f"line {i} of the long output"}) + "\n")
    pg.goto(st.ui)                                                                                  # (a reload: the console comes back from disk)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-project").filter(has_text="consoleproj").click()
    pg.get_by_test_id("orch-console-1").wait_for(timeout=20000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-console-1]')?.dataset.lines >= 200", timeout=10000)
    box = pg.get_by_test_id("orch-console-box-1")
    expect(box.evaluate("el => el.scrollHeight - el.scrollTop - el.clientHeight") < 30, "the console starts at the newest line")
    expect("line 600 of the long output" in box.inner_text(), "and shows it")
    before = int(pg.get_by_test_id("orch-console-1").get_attribute("data-lines"))
    box.evaluate("el => { el.scrollTop = 0; }")                                                     # scroll to the top: earlier lines load
    pg.wait_for_function(f"() => Number(document.querySelector('[data-testid=orch-console-1]')?.dataset.lines) > {before}", timeout=10000)
    expect(box.evaluate("el => el.scrollTop") > 0, "the view stays where the reader was after earlier lines are added")
    expect(pg.get_by_test_id("orch-console-jump-1").is_visible(), "scrolled up: a button leads back to the latest line")
    pg.get_by_test_id("orch-console-jump-1").click()
    expect(box.evaluate("el => el.scrollHeight - el.scrollTop - el.clientHeight") < 30, "and it does")
    expect(pg.locator("[data-testid=orch-console-line]").first.evaluate("el => getComputedStyle(el).whiteSpace") == "pre-wrap", "long lines wrap instead of running off to the side")


@case("gui", "Orchestrator: a Files tab with a right-click menu, and Launch once every stage is approved (terminal program, then web server in the browser)")
def gui_orchestrator_files_and_launch(c):
    pg, st = c.page, c.stack
    proj = orch_project(st, "launchproj")
    http("PUT", f"{st.api}/api/projects/{proj['id']}/permissions", {"mode": "trusted", "custom": {}})
    http("PUT", f"{st.api}/api/orchestrator/{proj['id']}/setup", {"request": "A tiny library", "models": {"coding": "fake-coder:1b"}, "test_command": f"{backend_python()} -m pytest -q tests", "auto_proceed": True})
    http("POST", f"{st.api}/api/orchestrator/{proj['id']}/stages/1/run", {"feedback": ""})
    work = Path(proj["path"])
    pg.goto(st.ui)
    pg.wait_for_selector("[data-testid=welcome]", timeout=30000)
    pg.get_by_test_id("welcome-orchestrator").click()
    pg.get_by_test_id("orch-project").filter(has_text="launchproj").click()
    pg.get_by_test_id("orch-right").wait_for(timeout=15000)
    pg.wait_for_selector("[data-testid=orch-stage-7][data-status=approved]", timeout=120000)

    tabs = pg.locator("[data-testid=orch-right] [role=tab]").evaluate_all("els => els.map(e => e.dataset.testid)")
    expect(tabs[0] == "orch-tab-files" and tabs[1] == "orch-tab-document" and "orch-tab-pipeline" not in tabs, f"the Files tab comes before Document and the pipeline is not a tab any more: {tabs}")
    pg.get_by_test_id("orch-tab-files").click()                                          # the files of the project folder
    pg.get_by_test_id("orch-files").wait_for(timeout=10000)
    for d in ("docs", "src", "tests"):
        pg.locator(f"[data-testid=tree-row][data-path='{d}']").wait_for(timeout=15000)
    top, viewer = pg.get_by_test_id("orch-files-top").bounding_box(), pg.get_by_test_id("orch-file-viewer").bounding_box()
    expect(viewer["y"] >= top["y"] + top["height"] - 2 and viewer["height"] > 100 and pg.get_by_test_id("orch-file-text").count() == 0 and pg.get_by_test_id("orch-file-name").inner_text() == "",
           f"the Files tab has two sections: the tree on top and the viewer below, there from the start and empty until a file is picked: {top} {viewer}")
    pg.locator("[data-testid=tree-row][data-path='src'] [data-testid=tree-item]").click()
    pg.locator("[data-testid=tree-row][data-path='src/app.py'] [data-testid=tree-item]").click()   # a file opens read only below the tree
    pg.get_by_test_id("orch-file-viewer").wait_for(timeout=10000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-file-text]')?.innerText.includes('def add')", timeout=10000)
    pg.get_by_test_id("orch-file-tab-changes").click()                                   # its changes, like git diff: src/app.py was written by an agent
    pg.get_by_test_id("orch-file-changes").wait_for(timeout=10000)
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-file-changes]')?.innerText.includes('+def add')", timeout=10000)
    expect("last change an agent made" in pg.get_by_test_id("orch-file-diff-note").inner_text() or "created" in pg.get_by_test_id("orch-file-diff-note").inner_text(), "the changes say what they are against")
    pg.get_by_test_id("orch-file-tab-file").click()
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-file-text]')?.innerText.includes('def add')", timeout=10000)
    pg.locator("[data-testid=tree-row][data-path='src']").click(button="right")          # the right-click menu of a folder
    for tid in ("ctx-reveal", "ctx-new-file", "ctx-new-folder", "ctx-copy-path", "ctx-rename", "ctx-delete"):
        expect(pg.get_by_test_id(tid).count() == 1, f"the folder menu should offer {tid}")
    pg.get_by_test_id("ctx-new-file").click()
    pg.get_by_test_id("name-input").fill("notes.txt")
    pg.get_by_test_id("name-ok").click()
    pg.locator("[data-testid=tree-row][data-path='src/notes.txt']").wait_for(timeout=15000)
    expect((work / "src" / "notes.txt").exists(), "the file is created in the project folder")
    pg.locator("[data-testid=tree-row][data-path='src/app.py']").click(button="right")   # and of a file
    for tid in ("ctx-open", "ctx-reveal", "ctx-open-with", "ctx-copy-path", "ctx-rename", "ctx-delete"):
        expect(pg.get_by_test_id(tid).count() == 1, f"the file menu should offer {tid}")
    pg.keyboard.press("Escape")

    pg.get_by_test_id("orch-launch").wait_for(timeout=10000)                             # every stage is approved: Launch
    pg.get_by_test_id("orch-done-card").wait_for(timeout=10000)
    pg.get_by_test_id("orch-launch-big").wait_for(timeout=10000)
    expect(pg.get_by_test_id("orch-done-card").count() == 1 and pg.get_by_test_id("orch-launch-big").count() == 1, f"the finished project also has a Launch card under the stages ({pg.get_by_test_id('orch-done-card').count()}, {pg.get_by_test_id('orch-launch-big').count()})")
    expect("Terminal program" in pg.get_by_test_id("orch-launch-kind").first.inner_text(), f"a program that runs in a terminal: {pg.get_by_test_id('orch-launch-kind').first.inner_text()}")
    pg.get_by_test_id("orch-launch").click()                                             # a terminal program: a terminal window runs it
    for _ in range(40):
        if st.desktop_log.exists() and "app.py" in st.desktop_log.read_text():
            break
        time.sleep(0.25)
    log = st.desktop_log.read_text() if st.desktop_log.exists() else ""
    expect("x-terminal-emulator" in log and "bash run.sh" in log and "launchproj" in log, f"the program should be started in a terminal window: {log!r}")

    port = free_port()                                                                   # a web server: started, opened in the browser, stopped
    pg.get_by_test_id("orch-launch-edit").first.click()
    pick(pg, "Launch kind", "Web server")
    pg.get_by_test_id("orch-launch-command").fill(f"{backend_python()} -m http.server {port} --bind 127.0.0.1")
    pg.get_by_test_id("orch-launch-port").fill(str(port))
    pg.get_by_test_id("orch-launch-save").click()
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-launch-kind]')?.innerText.includes('Web server')", timeout=10000)
    pg.get_by_test_id("orch-launch").click()
    pg.get_by_test_id("orch-launch-running").first.wait_for(timeout=40000)
    expect(f"http://localhost:{port}/" in pg.get_by_test_id("orch-launch-running").first.inner_text(), "the running server's address is shown")
    log = st.desktop_log.read_text()
    expect(f"xdg-open http://localhost:{port}/" in log, f"the browser is asked to open the server: {log!r}")
    expect(urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).status == 200, "the server really answers")
    pg.get_by_test_id("orch-launch-stop").first.click()
    pg.get_by_test_id("orch-launch-running").first.wait_for(state="detached", timeout=15000)
    time.sleep(0.4)
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1)
        expect(False, "the server should be stopped")
    except OSError:
        pass

    # the phases used skills, deployment is prepared by an agent and run in a terminal, and a skill can be made from the run
    pg.get_by_test_id("orch-fold-6").click()
    skills6 = pg.get_by_test_id("orch-skills-6").inner_text()
    expect("Writing tests" in skills6, f"the testing phase shows the skills chosen for it: {skills6!r}")
    system6 = next(r[0]["content"] for r in st.ollama_requests() if r and r[0].get("role") == "system" and any("STAGE 6 of 7" in str(m.get("content", ""))[:40] for m in r if m.get("role") == "user"))
    expect("### Skill: Writing tests" in system6, "the skill's instructions were in what the model was sent for that phase")
    pg.get_by_test_id("orch-deploy").scroll_into_view_if_needed()
    expect("Not prepared yet" in pg.get_by_test_id("orch-deploy-status").inner_text(), "deployment starts as not prepared")
    pg.get_by_test_id("orch-deploy-prepare").click()
    pg.wait_for_function("() => document.querySelector('[data-testid=orch-deploy-status]')?.innerText.includes('Ready to deploy')", timeout=60000)
    expect(pg.get_by_test_id("orch-deploy-command").input_value() == "docker compose up -d --build", "the deploy command is read from the deployment document")
    files = pg.get_by_test_id("orch-deploy-files").inner_text()
    expect("Dockerfile" in files and "docker-compose.yml" in files and "deployment.md" in files, f"the files the agent made are listed: {files!r}")
    expect((work / "Dockerfile").exists() and "Deploy: `docker compose up -d --build`" in (work / "docs" / "deployment.md").read_text(), "the files are in the project")
    before = st.desktop_log.read_text()
    pg.get_by_test_id("orch-deploy-run").click()
    for _ in range(40):
        if st.desktop_log.read_text() != before:
            break
        time.sleep(0.25)
    expect("docker compose up -d --build" in st.desktop_log.read_text()[len(before):], "Deploy runs the command in a terminal window")
    pg.get_by_test_id("orch-skill-from-run").click()                                       # keep what worked: a local model writes a skill from the run
    pg.get_by_test_id("skill-draft").click()
    pg.get_by_test_id("skill-wrote").wait_for(timeout=30000)
    pg.get_by_test_id("skill-save").click()
    for _ in range(40):
        if (work / ".zeus" / "skills" / "release-checklist" / "SKILL.md").is_file():
            break
        time.sleep(0.25)
    expect((work / ".zeus" / "skills" / "release-checklist" / "SKILL.md").is_file(), "the skill made from the run is saved for this project")
    # a failed Launch goes to the debugger by itself; it fixes, starts the project again to confirm, and the entry keeps the outcome
    http("PUT", f"{st.api}/api/orchestrator/{proj['id']}/launch", {"kind": "terminal", "command": "node nothere.js"})
    pg.get_by_test_id("orch-launch").click()
    http("PUT", f"{st.api}/api/orchestrator/{proj['id']}/launch", {"kind": "terminal", "command": "test -f debug_fix.txt"})   # the program "starts" once the debugger's fix is in the project
    pg.locator("[data-testid=orch-debug-entry][data-status=done]").wait_for(timeout=60000)
    box = pg.get_by_test_id("orch-input")
    expect("it starts" in pg.get_by_test_id("orch-debug-outcome").first.inner_text() and pg.get_by_test_id("orch-debug-launch").first.is_visible(), "the debugger started the project after the fix and says it came up")
    expect(pg.locator("[data-testid=orch-user-message][data-kind=debug]").count() == 1, "the report is a message in the conversation")
    expect("Cause: the report from the e2e run" in pg.get_by_test_id("orch-debug-summary").first.inner_text(), "the debugger's report is shown in the conversation")
    expect("1 file changed" in pg.get_by_test_id("orch-debug-outcome").first.inner_text(), "what it changed is summarised")
    expect((work / "debug_fix.txt").read_text() == "fixed\n" and "nothere.js" in (work / "docs" / "debug-log.md").read_text(), "the fix is in the project and the report in docs/debug-log.md")
    box.fill("/debug second concern")
    pg.get_by_test_id("orch-send").click()
    pg.wait_for_function("() => document.querySelectorAll('[data-testid=orch-debug-entry][data-status=done]').length === 2", timeout=60000)
    expect(any("Earlier debug reports" in json.dumps(r) for r in st.ollama_requests()[-4:]), "the second report was sent with what the first one found")        # (a summary request of the long conversation may come after it)
    pb, cb = pg.get_by_test_id("orch-pipeline-division").bounding_box(), pg.get_by_test_id("orch-conversation-division").bounding_box()
    expect(pg.get_by_test_id("orch-monitor").is_visible() and pg.get_by_test_id("orch-conversation").is_visible() and cb["x"] + cb["width"] <= pb["x"] + 2 and pb["width"] >= 400, f"the centre has two divisions: the conversation and its one prompt box on the left, the (wider) pipeline on the right: {pb} {cb}")
    expect(pg.locator("[data-testid=orch-prompt] textarea").count() == 1 and pg.locator("[data-testid^=orch-mode-]").count() == 0, "one prompt box, no mode buttons")
    sb, hd = pg.get_by_test_id("orch-sidebar"), pg.locator("main header").first
    studio_b, pipeline_b = sb.get_by_test_id("orch-studio-button").bounding_box(), sb.get_by_test_id("orch-page-pipeline").bounding_box()
    expect(pipeline_b["y"] > studio_b["y"] and hd.get_by_test_id("orch-page-pipeline").count() == 0 and hd.get_by_test_id("orch-studio-button").count() == 0, "the switch between Studio and Pipeline is in the left panel, Pipeline below Studio, and not in the header")
    hd.get_by_test_id("orch-permissions-label").wait_for(timeout=15000)
    lay, perm = hd.get_by_test_id("orch-layout-board").bounding_box(), hd.get_by_test_id("orch-permissions-label").bounding_box()
    expect(lay["y"] < perm["y"] - 2 or (__import__("builtins").abs(lay["y"] - perm["y"]) <= 12 and lay["x"] < perm["x"]), f"the Conversation / Board switch comes before the permissions dropdown: {lay} {perm}")
    ctl, ttl = hd.get_by_test_id("orch-controls").bounding_box(), hd.get_by_test_id("orch-title").bounding_box()
    conv = hd.get_by_test_id("orch-layout-pipeline").bounding_box()
    expect(abs(conv["x"] - ctl["x"]) <= 6 and ctl["x"] <= ttl["x"] and lay["y"] > ttl["y"], f"the controls start at the left edge of the centre panel, in a row under the title: {ctl} {ttl} {lay} {conv}")
    expect(re.fullmatch(r"Next: [A-Za-z ]+", pg.get_by_test_id("orch-next").inner_text()) is not None or "approved" in pg.get_by_test_id("orch-next").inner_text(), f"no numbers in the header: {pg.get_by_test_id('orch-next').inner_text()!r}")
    expect(pg.get_by_test_id("orch-left-skills").count() == 0 and pg.get_by_test_id("orch-new-run").count() == 0, "the left panel has no Skills tab and no New pipeline run button")
    if pg.get_by_test_id("orch-skills-section").get_attribute("data-open") != "true":             # the skills the agents used, in the left panel
        pg.get_by_test_id("orch-skills-toggle").click()
    pg.get_by_test_id("skills-panel").wait_for(timeout=10000)
    expect(pg.get_by_test_id("skills-used").is_visible() and "Orchestrator" in pg.get_by_test_id("skills-used").inner_text(), "the Skills section says which skills the Orchestrator's agents used")
    pg.locator("[data-testid=skill-used]").first.wait_for(timeout=10000)
    expect(pg.locator("[data-testid=skill-used]").count() >= 1, "and marks them in the list")
    pg.get_by_test_id("orch-tab-document").click()
    # the documents are in Obsidian's format, with an index note, and open in Obsidian from the Document tab
    srs = (work / "docs" / "01-srs.md").read_text()
    expect(srs.startswith("---\n") and "tags: [zeus, zeus/requirements]" in srs and "[[02-system-spec]]" in srs, f"a stage document has Obsidian properties and links: {srs[:200]!r}")
    index = (work / "docs" / "index.md").read_text()
    expect("[[01-srs]]" in index and "```mermaid" in index and (work / "docs" / ".obsidian" / "app.json").is_file(), "the docs folder has an index note and vault settings")
    pg.get_by_test_id("orch-tab-document").click()
    before = st.desktop_log.read_text()
    pg.get_by_test_id("orch-obsidian").click()
    for _ in range(40):
        if st.desktop_log.read_text() != before:
            break
        time.sleep(0.25)
    expect("obsidian://open?path=" in st.desktop_log.read_text()[len(before):], "Open in Obsidian hands an obsidian:// address to the system")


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
    expect("1 approval" in (row.get_by_test_id("orch-pending-badge").get_attribute("title") or ""), "the exclamation mark next to the project says how many wait")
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
    expect(abs(pg.get_by_test_id("orch-sidebar").bounding_box()["width"] - 288) <= 1, "a double click puts the pane back to its smallest width")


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
    # a skill for every project (typed by hand in the Skills tab)
    pg.get_by_test_id("sidebar-skills").click()
    pg.get_by_test_id("skills-panel").wait_for(timeout=10000)
    expect(pg.get_by_test_id("skill-item").filter(has_text="Writing tests").count() == 1, "the skills that come with Zeus-Agent are listed")
    pg.get_by_test_id("skill-new").click()
    pg.get_by_test_id("skill-name").fill("Release notes")
    pg.get_by_test_id("skill-description").fill("How we write release notes")
    pg.get_by_test_id("skill-instructions").fill("Group the notes by feature.")
    pick(pg, "Where to save", "All projects")
    pg.get_by_test_id("skill-save").click()
    pg.get_by_test_id("skill-item").filter(has_text="Release notes").wait_for(timeout=10000)
    sk = st.home / "skills" / "release-notes" / "SKILL.md"
    expect(sk.is_file() and "Group the notes by feature." in sk.read_text(), f"the skill should be saved in the user's zeus folder: {sk}")
    pg.get_by_role("button", name="Files", exact=True).first.click()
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
    pg.get_by_test_id("sidebar-new-agent").click()
    pg.get_by_test_id("kit-delete").first.wait_for(timeout=10000)
    pg.get_by_test_id("kit-delete").first.click()
    pg.get_by_test_id("confirm-ok").click()
    pg.get_by_test_id("kit-empty").wait_for(timeout=10000)
    pg.get_by_role("button", name="Close", exact=True).first.click()
    pg.get_by_test_id("sidebar-skills").click()
    pg.locator("[data-testid=skill-item][data-slug=release-notes]").get_by_test_id("skill-delete").click()
    pg.get_by_test_id("confirm-ok").click()
    pg.locator("[data-testid=skill-item][data-slug=release-notes]").wait_for(state="detached", timeout=10000)
    expect(not (proj_zeus / "agents").exists() and not (st.home / "skills").exists(), "deleting the last entry should leave no empty folder")


@case("gui", "Skills: a local model writes a skill, it is saved, and the engine then picks it for a matching request; memory about you and Zeus-Agent's notes persist")
def gui_skills_creator_and_engine(c):
    pg, st = c.page, c.stack
    enter(pg, st.ui)
    pg.get_by_test_id("sidebar-skills").click()
    pg.get_by_test_id("skills-panel").wait_for(timeout=10000)
    expect(int(pg.get_by_test_id("skills-count").inner_text().split()[0]) >= 10, "the skills that come with Zeus-Agent are listed")
    expect(pg.get_by_test_id("skills-auto").is_checked(), "skills are chosen automatically by default")
    pg.get_by_test_id("skill-new").click()                                                # the creator: describe it, a local model writes it
    pg.get_by_test_id("skill-describe").fill("how this project cuts a release")
    pg.get_by_test_id("skill-draft").click()
    pg.get_by_test_id("skill-wrote").wait_for(timeout=30000)
    expect(pg.get_by_test_id("skill-name").input_value() == "Release checklist", f"the draft fills the fields: {pg.get_by_test_id('skill-name').input_value()!r}")
    expect("cut a release" in pg.get_by_test_id("skill-triggers").input_value() and "## Procedure" in pg.get_by_test_id("skill-instructions").input_value(), "triggers and the procedure come from the model")
    pg.get_by_test_id("skill-instructions").fill(pg.get_by_test_id("skill-instructions").input_value() + "\n4. Announce it.")     # the user can still edit before saving
    pg.get_by_test_id("skill-save").click()
    item = pg.locator("[data-testid=skill-item][data-slug=release-checklist]")
    item.wait_for(timeout=10000)
    expect(item.get_attribute("data-scope") == "project", "it is saved for this project by default")
    f = st.project_dir / ".zeus" / "skills" / "release-checklist" / "SKILL.md"
    expect(f.is_file() and "triggers: release checklist, cut a release, ship a version" in f.read_text() and "4. Announce it." in f.read_text(), "the skill is a file with its triggers")
    pg.get_by_test_id("skills-try-input").fill("please cut a release of this project")        # which skills would a request get?
    pg.get_by_test_id("skills-try-go").click()
    pg.get_by_test_id("skills-try-result").wait_for(timeout=10000)
    expect("Release checklist" in pg.get_by_test_id("skills-try-result").inner_text(), "the preview names the new skill")
    n = len(st.ollama_requests())
    send(pg, "please cut a release of this project")                                       # and the engine uses it by itself
    pg.get_by_text(re.compile(r"Using the skills? .*Release checklist")).first.wait_for(timeout=30000)
    pg.get_by_test_id("skills-used").wait_for(timeout=10000)
    expect(pg.locator("[data-testid=skill-item][data-slug=release-checklist] [data-testid=skill-used]").count() == 1, "the Skills tab marks the skill that was used")
    pg.get_by_text("Hello from fake ollama").last.wait_for(timeout=30000)
    system = st.ollama_requests()[n][0]["content"]
    expect("### Skill: Release checklist" in system and "3. Tag the commit." in system, "the skill's instructions were put into what the model was sent")
    pg.get_by_test_id("skills-auto").uncheck()                                              # off: not chosen any more
    pg.wait_for_timeout(500)
    n = len(st.ollama_requests())
    send(pg, "please cut a release again")
    pg.get_by_text("Hello from fake ollama").nth(2).wait_for(timeout=30000)
    expect("### Skill:" not in st.ollama_requests()[n][0]["content"], "with automatic choice off no skill is added")
    pg.get_by_test_id("skills-auto").check()
    item.get_by_test_id("skill-delete").click()
    pg.get_by_test_id("confirm-ok").click()
    item.wait_for(state="detached", timeout=10000)

    pg.locator("textarea").first.fill("/memory")                                           # memory about you follows you into every project
    pg.locator("textarea").first.press("Enter")
    pg.get_by_test_id("memory-tabs").wait_for(timeout=10000)
    pg.get_by_test_id("memory-tab-user").click()
    pg.get_by_test_id("memory-global-note").fill("Prefers short answers")
    pg.get_by_test_id("memory-global-note").press("Enter")
    pg.wait_for_function("() => document.querySelector('[data-testid=memory-global-text]')?.value.includes('Prefers short answers')", timeout=10000)
    expect("/1,375" in pg.get_by_test_id("memory-global-usage").inner_text().replace(" ", ""), "the usage is shown against the limit")
    expect("Prefers short answers" in (st.home / "memories" / "USER.md").read_text(), "the memory is a plain file in ~/.zeus/memories")
    pg.get_by_test_id("memory-tab-notes").click()
    pg.get_by_test_id("memory-global-note").fill("This laptop has 16 GB of RAM")
    pg.get_by_test_id("memory-global-note").press("Enter")
    pg.wait_for_function("() => document.querySelector('[data-testid=memory-global-text]')?.value.includes('16 GB')", timeout=10000)
    pg.get_by_role("button", name="Close", exact=True).first.click()
    n = len(st.ollama_requests())
    send(pg, "Say hello once more")
    pg.get_by_text("Hello from fake ollama").nth(3).wait_for(timeout=30000)
    system = st.ollama_requests()[n][0]["content"]
    expect("USER PROFILE (who the user is)" in system and "Prefers short answers" in system and "16 GB" in system, "the next conversation starts with what is remembered")


@case("gui", "Agent orchestration: the plan (todo), a question with choices (clarify), subagents (delegate_task) and a script that calls tools (execute_code); the loop then keeps what it learned")
def gui_orchestration_tools_and_learning(c):
    pg, st = c.page, c.stack
    enter(pg, st.ui)
    proj = next(x for x in http("GET", f"{st.api}/api/projects") if x["path"] == str(st.project_dir))
    http("PUT", f"{st.api}/api/projects/{proj['id']}/permissions", {"mode": "trusted"})
    pg.reload()
    enter(pg, st.ui)
    pg.get_by_test_id("sidebar-skills").click()
    pg.get_by_test_id("skills-learning").wait_for(timeout=10000)
    expect(pg.get_by_test_id("skills-learning").is_checked(), "learning from finished work is on by default")
    send(pg, "PLAN_DEMO - actually, instead of guessing, do it step by step")                 # (a correction in the request: the loop will review it afterwards)
    pg.get_by_test_id("plan-card").wait_for(timeout=30000)
    expect("1/3 done" in pg.get_by_test_id("plan-progress").inner_text(), "the plan shows how far it is")
    expect(pg.get_by_test_id("plan-item-3").get_attribute("data-status") == "pending", "the sub-item is listed")
    pg.get_by_test_id("clarify-card").wait_for(timeout=30000)
    expect(pg.get_by_test_id("clarify-send").is_disabled(), "nothing to send before an answer is given")
    pg.get_by_test_id("clarify-choice-0-1").click()                                           # desktop
    pg.get_by_test_id("clarify-text-1").fill("my family")
    pg.get_by_test_id("clarify-send").click()
    pg.get_by_test_id("subagent-1").wait_for(timeout=30000)
    pg.locator("[data-testid=subagent-2][data-status=completed]").wait_for(timeout=30000)
    pg.get_by_text("All four tools worked.").wait_for(timeout=30000)
    work = Path(st.project_dir)
    expect((work / "script_made.txt").read_text() == "made by a script", "the script created the file through the tools")
    pg.get_by_text(re.compile(r"Learned: .*Plan then delegate")).first.wait_for(timeout=30000)
    for _ in range(40):                                                                      # (the review writes the skill, then says so: give the disk a moment)
        if (work / ".zeus" / "skills" / "plan-then-delegate" / "SKILL.md").is_file():
            break
        time.sleep(0.25)
    expect((work / ".zeus" / "skills" / "plan-then-delegate" / "SKILL.md").is_file(), "the skill the loop learned is saved in the project")
    expect(any("Likes plans with checkable steps" in e for e in (st.home / "memories" / "USER.md").read_text().split("§")), "what it learned about the user is remembered")
    pg.locator("[data-testid=skill-item][data-slug=plan-then-delegate]").wait_for(timeout=10000)
    expect("learned" in pg.locator("[data-testid=skill-item][data-slug=plan-then-delegate]").inner_text(), "the Skills tab shows it came from the loop")
    pg.get_by_test_id("skills-learning").uncheck()
    pg.wait_for_timeout(500)
    expect(http("GET", f"{st.api}/api/kit")["learning"] is False, "learning can be turned off")
    pg.get_by_test_id("skills-learning").check()
    item = pg.locator("[data-testid=skill-item][data-slug=plan-then-delegate]")                    # clean up what the loop made (the next cases expect a clean project)
    item.get_by_test_id("skill-delete").click()
    pg.get_by_test_id("confirm-ok").click()
    item.wait_for(state="detached", timeout=10000)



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


@case("cli", "/skills lists the skills, shows which ones a request would get, and /memory shows what follows you across projects")
def cli_skills(c):
    t = c.term = Term(c.stack, ["--model", "fake-coder:1b", str(c.stack.project_dir)])
    expect(t.wait_for("Ask Zeus-Agent", 40), "prompt never appeared:\n" + t.screen())
    t.buf = ""
    t.send("/skills")
    expect(t.wait_for("available", 20) and t.wait_for("/test-writing", 5) and t.wait_for("built in", 5) and t.wait_for("/skills try", 5), "no skills list:\n" + t.screen())
    t.buf = ""
    t.send("/skills try write pytest tests for the parser")
    expect(t.wait_for("Writing tests", 20) and t.wait_for("score", 5), "no preview:\n" + t.screen())
    t.buf = ""
    t.send("/skills debugging")
    expect(t.wait_for("Procedure", 20) and t.wait_for("Triggers:", 5), "the skill is not shown:\n" + t.screen())
    t.buf = ""
    t.send("/skills new how this project cuts a release")                                 # a local model writes it; the terminal asks before saving
    expect(t.wait_for("Draft: Release checklist", 40) and t.wait_for("Save the skill", 10), "no draft:\n" + t.screen())
    t.send("", enter=True)                                                               # "Save the skill where?": the first choice (this project)
    expect(t.wait_for("❯ No", 10), "no confirmation:\n" + t.screen())                  # (the terminal redraws in pieces: look for the Yes/No list)
    t.send("\x1b[A", enter=False)                                                         # Up: from No to Yes
    t.send("", enter=True)
    expect(t.wait_for("saved Release checklist", 20), "not saved:\n" + t.screen())
    f = c.stack.project_dir / ".zeus" / "skills" / "release-checklist" / "SKILL.md"
    expect(f.is_file() and "cut a release" in f.read_text(), "the skill is not a file in the project")
    t.buf = ""
    t.send("/skills delete release-checklist")
    expect(t.wait_for("❯ No", 10), "no delete confirmation:\n" + t.screen())
    t.send("\x1b[A", enter=False)
    t.send("", enter=True)
    expect(t.wait_for("deleted Release checklist", 20) and not f.exists(), "not deleted:\n" + t.screen())
    t.buf = ""
    t.send("/memory user add Prefers short answers")
    expect(t.wait_for("saved to", 20) and t.wait_for("user memory", 5), "user memory not saved:\n" + t.screen())
    t.buf = ""
    t.send("/memory user")
    expect(t.wait_for("About you", 20) and t.wait_for("Prefers short answers", 5) and t.wait_for("1,375", 5), "user memory not shown:\n" + t.screen())
    t.close()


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
