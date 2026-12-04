"""What Launch does for a finished project: reading the project to say web server, page, terminal program or window program."""
import json

from app.orchestrator import launch as L

from .pipelines import add as add_pipeline


def write(root, files):
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


def test_an_express_server_is_a_web_project_on_its_port(tmp_path):
    write(tmp_path, {"package.json": json.dumps({"scripts": {"start": "node server.js"}, "dependencies": {"express": "^4"}}), "server.js": "app.listen(4100, () => {})"})
    p = L.detect(tmp_path)
    assert p["kind"] == "web" and p["command"] == "npm start" and p["port"] == 4100 and p["url"] == "http://localhost:4100/"


def test_a_node_server_in_src_runs_from_there_with_the_framework_default_port(tmp_path):
    write(tmp_path, {"src/package.json": json.dumps({"scripts": {"dev": "vite"}, "devDependencies": {"vite": "^5"}})})
    p = L.detect(tmp_path)
    assert p["kind"] == "web" and p["command"] == "cd src && npm run dev" and p["port"] == 5173


def test_a_node_program_without_a_server_runs_in_the_terminal(tmp_path):
    write(tmp_path, {"package.json": json.dumps({"main": "cli.js", "bin": {"tool": "cli.js"}}), "cli.js": "console.log('hi')"})
    p = L.detect(tmp_path)
    assert p["kind"] == "terminal" and p["command"] == "node cli.js" and p["port"] is None


def test_fastapi_flask_and_django(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    write(a, {"main.py": "from fastapi import FastAPI\napp = FastAPI()\n"})
    assert L.detect(a)["command"] == "python3 -m uvicorn main:app --port 8000" and L.detect(a)["kind"] == "web" and L.detect(a)["port"] == 8000
    write(b, {"app.py": "from flask import Flask\napp = Flask(__name__)\nif __name__ == '__main__':\n    app.run(port=5055)\n"})
    pb = L.detect(b)
    assert pb["kind"] == "web" and pb["command"] == "python3 app.py" and pb["port"] == 5055
    write(c, {"manage.py": "import django\n# django settings", "site/settings.py": ""})
    assert L.detect(c)["command"] == "python3 manage.py runserver 8000"


def test_a_python_script_is_a_terminal_program_and_uses_the_venv_when_there_is_one(tmp_path):
    write(tmp_path, {"main.py": "print('hi')\n"})
    assert L.detect(tmp_path) == {"kind": "terminal", "command": "python3 main.py", "port": None, "url": None, "why": "a terminal program (main.py)"}
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    assert L.detect(tmp_path)["command"] == ".venv/bin/python main.py"


def test_a_tkinter_program_is_a_window_program(tmp_path):
    write(tmp_path, {"gui.py": "import tkinter as tk\nroot = tk.Tk()\n"})
    assert L.detect(tmp_path)["kind"] == "desktop"


def test_go_and_rust(tmp_path):
    g, r, w = tmp_path / "g", tmp_path / "r", tmp_path / "w"
    write(g, {"go.mod": "module x", "main.go": 'package main\nfunc main() { http.ListenAndServe(":9090", nil) }'})
    assert (L.detect(g)["kind"], L.detect(g)["port"], L.detect(g)["command"]) == ("web", 9090, "go run .")
    write(r, {"Cargo.toml": '[package]\nname = "x"\n'})
    assert (L.detect(r)["kind"], L.detect(r)["command"]) == ("terminal", "cargo run")
    write(w, {"Cargo.toml": '[dependencies]\naxum = "0.7"\n'})
    assert L.detect(w)["kind"] == "web" and L.detect(w)["port"] == 8080


def test_a_plain_web_page_is_opened_as_a_file(tmp_path):
    write(tmp_path, {"index.html": "<h1>hi</h1>", "styles.css": ""})
    p = L.detect(tmp_path)
    assert p["kind"] == "static" and p["url"] == str(tmp_path / "index.html") and p["command"] == ""


def test_a_server_wins_over_the_page_it_serves_and_nothing_known_says_so(tmp_path):
    write(tmp_path, {"index.html": "<h1>x</h1>", "s.js": "const app = require('express')(); app.listen(3100)", "package.json": json.dumps({"scripts": {"start": "node s.js"}, "dependencies": {"express": "4"}})})
    assert L.detect(tmp_path)["kind"] == "web" and L.detect(tmp_path)["port"] == 3100
    empty = tmp_path / "empty"
    empty.mkdir()
    p = L.detect(empty)
    assert p["kind"] == "unknown" and "Set the launch command" in p["why"]


def test_what_the_user_sets_replaces_what_was_found(tmp_path):
    write(tmp_path, {"main.py": "print(1)\n"})
    p = L.detect(tmp_path, {"kind": "web", "command": "python3 -m http.server 8123", "port": 8123})
    assert p["kind"] == "web" and p["command"] == "python3 -m http.server 8123" and p["port"] == 8123 and p["url"] == "http://localhost:8123/" and p["why"] == "set by you"
    assert L.override_from({"kind": "bogus", "command": "  a   b ", "port": "99999"}) == {"command": "a b"}
    assert L.override_from({"kind": "web", "port": "8080"}) == {"kind": "web", "port": 8080}


def test_a_main_that_is_not_there_is_not_an_entry_point_and_the_real_server_is_found(tmp_path):
    """The layout of a generated shop: package.json with the npm-init main (index.js, not there) and test scripts only, the server in src/backend/app.js, a page at the root."""
    write(tmp_path, {"package.json": json.dumps({"main": "index.js", "scripts": {"test": "mocha"}, "devDependencies": {"mocha": "^10"}}), "index.html": "<h1>shop</h1>",
                     "src/backend/app.js": "const express = require('express');\nconst app = express();\napp.listen(process.env.PORT || 4200, () => {});\n",
                     "src/backend/package.json": "{}", "tests/backend/a.test.js": "const express = require('express'); app.listen(1);"})
    p = L.detect(tmp_path)
    assert p["kind"] == "web" and p["command"] == "node src/backend/app.js" and p["port"] == 4200                        # not `node index.js`, and not the test file
    assert [a["kind"] for a in p["alternatives"]] == ["static"] and p["alternatives"][0]["url"] == str(tmp_path / "index.html")     # the API-only server could be the wrong thing to open


def test_a_start_script_that_names_a_path_from_the_project_folder_runs_from_there(tmp_path):
    write(tmp_path, {"src/package.json": json.dumps({"scripts": {"start": "node src/backend/app.js"}, "dependencies": {"express": "4"}}), "src/backend/app.js": "express().listen(5050)"})
    p = L.detect(tmp_path)
    assert p["command"] == "node src/backend/app.js" and p["port"] == 5050                                                # (from src/, that path would not exist)


def test_a_start_script_for_a_file_that_is_not_there_is_not_trusted(tmp_path):
    write(tmp_path, {"package.json": json.dumps({"scripts": {"start": "node nothing.js"}, "dependencies": {"express": "4"}}), "index.html": "<p>x</p>"})
    assert L.detect(tmp_path)["kind"] == "static"


def test_a_server_that_serves_pages_has_no_alternative(tmp_path):
    write(tmp_path, {"package.json": json.dumps({"main": "server.js", "dependencies": {"express": "4"}}), "server.js": "const app = require('express')();\napp.use(express.static('public'));\napp.listen(3001)", "index.html": "<p>x</p>"})
    assert "alternatives" not in L.detect(tmp_path)


def test_a_script_that_is_not_there_is_named(tmp_path):
    write(tmp_path, {"src/app.js": "x", "main.py": "x"})
    assert L.missing_file(tmp_path, "node index.js") == "index.js"
    assert L.missing_file(tmp_path, "cd src && node app.js") is None
    assert L.missing_file(tmp_path, "cd src && node server.js") == "src/server.js"
    assert L.missing_file(tmp_path, "python3 main.py") is None and L.missing_file(tmp_path, ".venv/bin/python gone.py") == "gone.py"
    assert L.missing_file(tmp_path, "bash deploy.sh") == "deploy.sh"
    assert L.missing_file(tmp_path, "npm start") is None and L.missing_file(tmp_path, "python3 -m http.server 8000") is None and L.missing_file(tmp_path, "cargo run") is None


def test_the_tooltip_line(tmp_path):
    write(tmp_path, {"main.py": "print(1)\n"})
    assert L.describe(L.detect(tmp_path)).startswith("Runs it in a terminal window (a terminal program (main.py)). Command: python3 main.py")


# ------------------------------------------------------------------ through the API: the Launch button
import socket
import sys
import time
import urllib.request

import pytest

from app.orchestrator.state import Store
from app.system import fileops, web

from ..api.scripted_ollama import api, project  # noqa: F401


@pytest.fixture
def proj(api, monkeypatch):
    """A project whose pipeline is finished, with the operating-system actions recorded instead of done."""
    p = project(api, "done")
    root = api.tmp / "done"
    api.root, api.pid = root, p["id"]
    api.opened, api.terminals, api.pages = [], [], []
    monkeypatch.setattr(web, "open_in_browser", lambda url: api.opened.append(url))
    monkeypatch.setattr(fileops, "open_terminal", lambda cwd, cmd: (api.terminals.append((cwd, cmd)) or "fake-terminal"))
    monkeypatch.setattr(fileops, "open_default", lambda path: api.pages.append(str(path)))
    api.put(f"/api/orchestrator/{p['id']}/setup", json={"request": "x"})
    return api


def finish(api_):
    store = Store(str(api_.root))
    store.mutate(store.load(), lambda s: [e.update(status="approved") for e in s["stages"].values()])


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_launch_waits_until_every_stage_is_approved(proj):
    (proj.root / "main.py").write_text("print('hi')\n")
    v = proj.get(f"/api/orchestrator/{proj.pid}/launch").json()
    assert v["ready"] is False and "every stage is approved" in v["blocked"] and v["plan"]["kind"] == "terminal"
    r = proj.post(f"/api/orchestrator/{proj.pid}/launch")
    assert r.status_code == 409 and "approved" in r.json()["detail"] and proj.terminals == []
    finish(proj)
    assert proj.get(f"/api/orchestrator/{proj.pid}/launch").json()["ready"] is True


def test_a_terminal_program_is_run_in_a_terminal_window(proj):
    (proj.root / "main.py").write_text("print('hi')\n")
    finish(proj)
    r = proj.post(f"/api/orchestrator/{proj.pid}/launch").json()
    assert r["ok"] and r["kind"] == "terminal" and r["terminal"] == "fake-terminal" and len(proj.terminals) == 1 and proj.terminals[0][0] == str(proj.root) and proj.terminals[0][1].startswith("bwrap ") and "bash run.sh" in proj.terminals[0][1] and "--unshare-net" in proj.terminals[0][1] and proj.opened == []


def test_a_web_page_is_opened_in_the_browser_as_a_file(proj):
    (proj.root / "index.html").write_text("<h1>hi</h1>")
    finish(proj)
    r = proj.post(f"/api/orchestrator/{proj.pid}/launch").json()
    assert r["kind"] == "static" and proj.pages == [str(proj.root / "index.html")]


def test_a_web_server_is_started_waited_for_and_opened_then_stopped(proj):
    port = free_port()
    finish(proj)
    v = proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"kind": "web", "command": f"{sys.executable} -m http.server {port} --bind 127.0.0.1", "port": port}).json()
    assert v["plan"]["kind"] == "web" and v["plan"]["url"] == f"http://localhost:{port}/" and v["plan"]["why"] == "set by you"
    r = proj.post(f"/api/orchestrator/{proj.pid}/launch")
    assert r.status_code == 200, r.text
    assert r.json()["url"] == f"http://localhost:{port}/" and proj.opened == [f"http://localhost:{port}/"]
    assert urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).status == 200                    # it is really serving
    state = proj.get(f"/api/orchestrator/{proj.pid}/launch").json()
    assert state["running"]["url"] == f"http://localhost:{port}/" and state["running"]["kind"] == "web"
    again = proj.post(f"/api/orchestrator/{proj.pid}/launch").json()                                       # a second click opens it again, it does not start a second server
    assert again["already"] is True and proj.opened == [f"http://localhost:{port}/"] * 2
    stopped = proj.delete(f"/api/orchestrator/{proj.pid}/launch").json()
    assert stopped["stopped"] is True and stopped["running"] is None
    time.sleep(0.3)
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=0.5)
    assert proj.delete(f"/api/orchestrator/{proj.pid}/launch").json()["stopped"] is False


def test_a_server_that_dies_is_reported_with_its_output(proj):
    finish(proj)
    proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"kind": "web", "command": "echo cannot bind; exit 3", "port": free_port()})
    r = proj.post(f"/api/orchestrator/{proj.pid}/launch")
    assert r.status_code == 502 and "exit 3" in r.json()["detail"] and "cannot bind" in r.json()["detail"] and proj.opened == []
    assert proj.get(f"/api/orchestrator/{proj.pid}/launch").json()["running"] is None


def test_a_command_for_a_file_that_is_not_there_is_refused_before_a_terminal_opens(proj):
    finish(proj)
    proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"kind": "terminal", "command": "node index.js"})
    r = proj.post(f"/api/orchestrator/{proj.pid}/launch")
    assert r.status_code == 400 and "index.js was not found" in r.json()["detail"] and "gear" in r.json()["detail"] and proj.terminals == []


def test_unknown_projects_and_forbidden_commands_are_refused(proj):
    finish(proj)
    r = proj.post(f"/api/orchestrator/{proj.pid}/launch")
    assert r.status_code == 400 and "Set the launch command" in r.json()["detail"]
    bad = proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"kind": "terminal", "command": "sudo rm -rf /"})
    assert bad.status_code == 400 and "never allowed" in bad.json()["detail"]
    ok = proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"kind": "terminal", "command": "echo hi"}).json()
    assert ok["plan"]["command"] == "echo hi"
    assert proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"reset": True}).json()["plan"]["kind"] == "unknown"        # forget what was set


def test_launch_is_for_the_app_itself(proj):
    finish(proj)
    (proj.root / "main.py").write_text("print(1)\n")
    h = {"origin": "https://evil.example"}
    assert proj.post(f"/api/orchestrator/{proj.pid}/launch", headers=h).status_code == 403
    assert proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"kind": "web"}, headers=h).status_code == 403
    assert proj.delete(f"/api/orchestrator/{proj.pid}/launch", headers=h).status_code == 403
    assert proj.terminals == []


def test_each_pipeline_launches_on_its_own_and_closing_the_app_stops_servers(proj):
    port = free_port()
    finish(proj)
    proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"kind": "web", "command": f"{sys.executable} -m http.server {port} --bind 127.0.0.1", "port": port})
    assert proj.post(f"/api/orchestrator/{proj.pid}/launch").status_code == 200
    other = add_pipeline(proj.root, "second")["id"]
    assert proj.get(f"/api/orchestrator/{proj.pid}/launch", params={"pipeline": other}).json()["running"] is None          # not the same program
    import asyncio
    asyncio.run(proj.app.state.ctx.release())                                                                      # closing the app
    time.sleep(0.5)
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=0.5)


# ------------------------------------------------------------------ the terminal window
def test_the_terminal_command_for_each_emulator():
    have = lambda *names: (lambda n: f"/usr/bin/{n}" if n in names else None)               # noqa: E731
    gt = fileops.terminal_command("/p", "python3 main.py", which=have("gnome-terminal"))
    assert gt[:4] == ["/usr/bin/gnome-terminal", "--", "bash", "-lc"] and "cd /p && python3 main.py" in gt[4] and "Press Enter to close" in gt[4]
    assert fileops.terminal_command("/p", "x", which=have("konsole"))[:3] == ["/usr/bin/konsole", "-e", "bash"]
    assert fileops.terminal_command("/p", "x", which=have("xfce4-terminal"))[1] == "-x"
    assert fileops.terminal_command("/p", "x", which=have("xterm"))[:2] == ["/usr/bin/xterm", "-e"]
    assert fileops.terminal_command("/p", "x", which=have()) is None
    assert fileops.terminal_command("/p", "x", which=have("xterm", "kitty"), preferred="kitty")[0] == "/usr/bin/kitty"
    assert "cd '/my dir' &&" in fileops.terminal_command("/my dir", "x", which=have("xterm"))[-1]                 # a folder with a space is quoted


def test_no_terminal_installed_says_what_to_do(monkeypatch):
    monkeypatch.setattr(fileops, "terminal_command", lambda *a, **k: None)
    with pytest.raises(RuntimeError, match="no terminal program was found"):
        fileops.open_terminal("/p", "python3 main.py")


def test_a_server_that_only_answers_with_data_is_told_apart_from_one_with_a_page(tmp_path):
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body, kind = (b'{"message":"API"}', "application/json") if self.server.mode == "json" else (b"<h1>page</h1>", "text/html")
            code = 404 if self.server.mode == "404" else 200
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/"
    try:
        for mode, expected in (("json", True), ("html", False), ("404", True)):
            srv.mode = mode
            assert L.answers_with_data(url) is expected, mode
    finally:
        srv.shutdown()
    assert L.answers_with_data("http://127.0.0.1:1/") is False


def test_launch_opens_the_projects_own_page_when_the_server_has_only_an_api(proj):
    """orch1: a server whose / answers JSON, next to an index.html the server does not serve."""
    finish(proj)
    port = free_port()
    (proj.root / "index.html").write_text("<h1>shop</h1>")
    (proj.root / "api_server.py").write_text(
        "import http.server\nclass H(http.server.BaseHTTPRequestHandler):\n    def do_GET(self):\n        self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(b'{\"message\":\"API\"}')\n"
        f"    def log_message(self,*a): pass\nhttp.server.HTTPServer(('127.0.0.1',{port}),H).serve_forever()\n")
    proj.put(f"/api/orchestrator/{proj.pid}/launch", json={"kind": "web", "command": f"{sys.executable} api_server.py", "port": port})
    r = proj.post(f"/api/orchestrator/{proj.pid}/launch")
    try:
        assert r.status_code == 200, r.text
        assert "only answers with data" in r.json()["note"] and proj.pages == [str(proj.root / "index.html")] and proj.opened == []
    finally:
        proj.delete(f"/api/orchestrator/{proj.pid}/launch")
