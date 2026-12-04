"""The debugger's launch check: it starts the project and sees whether it comes up."""
import asyncio
import socket
import sys

from app.orchestrator import smoke


def run(root, override=None, seconds=8.0):
    return asyncio.run(smoke.check(root, override, seconds))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_server_that_answers_is_ok(tmp_path):
    port = free_port()
    res = run(tmp_path, {"kind": "web", "command": f"{sys.executable} -m http.server {port}", "port": port})
    assert res["ok"] is True and "answered" in res["detail"]


def test_a_program_that_crashes_is_reported_with_its_output(tmp_path):
    (tmp_path / "main.py").write_text("raise SystemExit('boom')\n")
    res = run(tmp_path, {"kind": "terminal", "command": f"{sys.executable} main.py"})
    assert res["ok"] is False and "boom" in res["output"]


def test_a_missing_interpreter_is_a_failure_not_a_crash(tmp_path):
    port = free_port()
    res = run(tmp_path, {"kind": "web", "command": ".venv/bin/python app.py", "port": port})
    assert res["ok"] is False


def test_a_project_that_cannot_be_started_is_not_judged(tmp_path):
    assert run(tmp_path)["ok"] is None


def test_a_never_allowed_command_is_not_run(tmp_path):
    assert run(tmp_path, {"kind": "terminal", "command": "sudo rm -rf /"})["ok"] is None


def test_run_sh_makes_a_project_launchable_from_a_clean_checkout(tmp_path):
    """The launcher script creates the venv, installs the requirements and starts the server; the check then sees it answer."""
    from app.orchestrator import launch
    port = free_port()
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text(f"from http.server import HTTPServer, BaseHTTPRequestHandler\nPORT = {port}\nclass H(BaseHTTPRequestHandler):\n    def do_GET(self):\n        self.send_response(200); self.end_headers(); self.wfile.write(b'hi')\nHTTPServer(('127.0.0.1', PORT), H).serve_forever()\n")
    (tmp_path / "requirements.txt").write_text("# none\n")
    fixed = launch.ensure_script(tmp_path, None)
    assert fixed["command"] == "bash run.sh" and fixed["kind"] == "web" and fixed["port"] == port
    text = (tmp_path / "run.sh").read_text()
    assert "python3 -m venv" in text and "pip install -q -r" in text and 'exec "$ROOT/.venv/bin/python" app.py' in text
    res = run(tmp_path, fixed, seconds=60)
    assert res["ok"] is True, res
    assert launch.ensure_script(tmp_path, fixed) == fixed                              # asking again changes nothing


def test_a_users_own_launch_command_and_a_script_they_wrote_are_respected(tmp_path):
    from app.orchestrator import launch
    assert launch.ensure_script(tmp_path, {"command": "make run"}) is None
    (tmp_path / "run.sh").write_text("#!/bin/bash\necho hi\n")
    assert launch.ensure_script(tmp_path, None)["command"] == "bash run.sh"
    assert (tmp_path / "run.sh").read_text() == "#!/bin/bash\necho hi\n"
