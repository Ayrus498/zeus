"""The sandbox of the commands the Orchestrator runs (bubblewrap): no owner files, no network (except a dependency install, and then only the registries), no writes outside the project, and it fails
closed. The tests use a project folder under the owner's cache folder, not /tmp, so `..` is a real folder outside the project."""
import asyncio
import os
import shutil
import socket
import sys
import threading
import time
import types
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from app.orchestrator.pipeline import Pipeline
from app.orchestrator.runlog import RunLog
from app.orchestrator.stages import BY_N
from app.toolchain import sandbox as sbx
from app.toolchain.engine import ToolEngine

pytestmark = pytest.mark.skipif(not sbx.Sandbox(".").ready()[0], reason="bubblewrap cannot run here")


@pytest.fixture
def box(db):
    """A project folder in the owner's cache (outside /tmp), a secret beside it, and a ToolContext whose commands run in the sandbox."""
    from ..conftest import Harness
    base = Path.home() / ".cache" / f"zeus-sbx-test-{uuid.uuid4().hex[:8]}"
    proj = base / "proj"
    proj.mkdir(parents=True)
    secret = base / "ssh" / "id_rsa"
    secret.parent.mkdir()
    secret.write_text("TOP SECRET KEY")
    h = Harness(db, proj, "trusted", ["once"] * 40)                                      # (an install asks even in trusted mode: the owner says yes)
    h.ctx.sandbox = sbx.Sandbox(str(proj), extra_hosts=("127.0.0.1",))
    h.base, h.proj, h.secret = base, proj, secret
    yield h
    shutil.rmtree(base, ignore_errors=True)


async def run(h, command, **kw):
    return await h.call("run_command", command=command, reason="test", **kw)


async def test_the_owners_files_are_not_visible_and_the_failure_is_a_finding(box):
    r = await run(box, f"cat {box.secret}")                                             # AC1: ~/.ssh/id_rsa and the like
    assert not r["ok"] and "TOP SECRET KEY" not in r["output"] and "No such file" in r["output"]
    assert r["sandbox"]["backend"] == "bwrap" and r["sandbox"]["network"] == "off"
    assert any("probably denied it" in f for f in r["sandbox"]["findings"])
    assert {"sandbox", "sandbox_denied"} <= {e["type"] for e in box.events}                 # the engine reports both
    listing = (await run(box, f"ls -A {Path.home()}"))["output"].split("\n", 1)[1].split()
    assert ".cache" in listing and not {".ssh", ".zeus", ".gnupg", ".aws", ".config", ".local", "Downloads"} & set(listing)       # only the way to the project (and to a shown toolchain) exists: no ~/.ssh, ~/.zeus...
    assert not (await run(box, f"test -e {Path.home() / '.zeus'}"))["ok"] and not (await run(box, f"test -e {Path.home() / '.ssh'}"))["ok"]


async def test_a_denied_access_reaches_the_run_log(box, tmp_path):
    pipe = Pipeline(types.SimpleNamespace(tools=ToolEngine()))
    log = RunLog(tmp_path / "orch")
    run_id = log.new_run("t")
    ok, out, denied = await pipe._run_tests(box.ctx, BY_N[7], f"cat {box.secret}", log, run_id, 0)
    assert not ok and not denied
    kinds = [e for e in log.read(run_id) if e["kind"] in ("sandbox", "sandbox_denied")]
    assert kinds[0]["kind"] == "sandbox" and kinds[0]["backend"] == "bwrap" and kinds[0]["network"] == "off"
    assert kinds[1]["kind"] == "sandbox_denied" and "probably denied it" in kinds[1]["finding"]


async def test_nothing_outside_the_project_can_be_written(box):
    r = await run(box, "echo x > ../outside.txt")                                       # AC3
    assert not r["ok"] and not (box.base / "outside.txt").exists()
    assert (await run(box, "echo mine > inside.txt && cat inside.txt"))["ok"] and (box.proj / "inside.txt").read_text() == "mine\n"
    assert not (await run(box, "echo x > /usr/zeus-test"))["ok"] and not (await run(box, "echo x > /etc/zeus-test"))["ok"]
    (box.proj / ".git").mkdir()
    (box.proj / ".git" / "HEAD").write_text("ref")
    assert not (await run(box, "echo x > .git/HEAD"))["ok"] and (box.proj / ".git" / "HEAD").read_text() == "ref"           # the history is read-only
    (box.proj / ".zeus").mkdir()
    (box.proj / ".zeus" / "state.json").write_text("{}")
    assert not (await run(box, "cat .zeus/state.json"))["ok"]                              # Zeus-Agent's own data is not visible


async def test_there_is_no_network_unless_it_is_a_dependency_install(box):
    probe = ("import socket,sys\n"
             "try:\n    socket.create_connection(('1.1.1.1', 443), timeout=3)\nexcept OSError as e:\n    print('blocked', e); sys.exit(7)\n")
    (box.proj / "probe.py").write_text(probe)
    r = await run(box, "python3 probe.py")                                              # AC2: an outbound connection fails with the network off
    assert not r["ok"] and "blocked" in r["output"] and r["sandbox"]["network"] == "off"
    r = await run(box, "echo pip install is only a word here; python3 probe.py")           # a dependency install may reach the registries only: not 1.1.1.1
    assert not r["ok"] and r["sandbox"]["network"] == "registries" and "blocked" in r["output"]


async def test_a_dependency_install_reaches_an_allowed_registry_and_nothing_else(box):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"registry-ok")

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    box.ctx.sandbox = sbx.Sandbox(str(box.proj), extra_hosts=("127.0.0.1",), extra_ports=(port,))
    (box.proj / "via_proxy.py").write_text(
        "import socket,sys\n"
        "def connect(target):\n"
        "    s = socket.create_connection(('127.0.0.1', 3128), timeout=5)\n"
        "    s.sendall(f'CONNECT {target} HTTP/1.1\\r\\nHost: {target}\\r\\n\\r\\n'.encode())\n"
        "    return s, s.recv(200).decode()\n"
        f"s, head = connect('127.0.0.1:{port}')\n"
        "assert ' 200 ' in head, head\n"
        "s.sendall(b'GET / HTTP/1.0\\r\\n\\r\\n')\n"
        "body = b''\n"
        "while True:\n    d = s.recv(4096)\n    if not d: break\n    body += d\n"
        "print('got', body.split(b'\\r\\n\\r\\n')[-1].decode())\n"
        "s2, head2 = connect('example.com:443')\n"
        "print('other host:', head2.split(chr(13))[0])\n")
    r = await run(box, "echo pip install nothing; python3 via_proxy.py")                 # AC2: succeeds in a dependency install when the host is allowed...
    srv.shutdown()
    assert r["ok"], r["output"]
    assert "got registry-ok" in r["output"] and "other host: HTTP/1.1 403" in r["output"]       # ...and anything not on the list is refused
    assert any("refused example.com:443" in f for f in r["sandbox"]["findings"]) and "127.0.0.1:%d" % port in r["sandbox"]["reached"]


async def test_environment_secrets_do_not_pass_and_home_is_inside_the_sandbox(box, monkeypatch):
    monkeypatch.setenv("MY_API_KEY", "sk-secret-123")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    r = await run(box, 'echo "[$MY_API_KEY][$AWS_SECRET_ACCESS_KEY][$HOME]"; env | sort')
    assert r["ok"] and "[][][/tmp/home]" in r["output"] and "sk-secret" not in r["output"] and "aws-secret" not in r["output"]
    names = {l.split("=", 1)[0] for l in r["output"].splitlines() if "=" in l and not l.startswith("[")}
    assert names <= {"PATH", "HOME", "TMPDIR", "LANG", "TERM", "PYTHONUNBUFFERED", "NO_COLOR", "ZEUS_SANDBOX", "PWD", "SHLVL", "_", "OLDPWD", "VIRTUAL_ENV"}, names


async def test_the_projects_own_venv_python_and_the_python_shim_work(box):
    r = await run(box, "python3 -m venv --without-pip .venv && .venv/bin/python -c 'import sys; print(\"venv\", sys.prefix)'")
    assert r["ok"] and f"venv {box.proj}/.venv" in r["output"]                           # the venv is not hidden: the tests depend on it
    r = await run(box, "python --version")                                              # models write `python`
    assert r["ok"] and "Python 3" in r["output"]


async def test_limits_a_timeout_kills_the_whole_group_and_the_output_is_capped(box):
    res = await box.ctx.runner.run("t1", "sleep 30 & sleep 30", str(box.proj), 1, sandbox=box.ctx.sandbox)
    assert res["status"] == "timeout" and res["duration"] < 6 and res["sandbox"]["backend"] == "bwrap"
    await asyncio.sleep(0.6)
    assert os.system("pgrep -f '[s]leep 30' >/dev/null") != 0                           # nothing was left behind
    out = (await run(box, "yes x | head -c 400000"))["output"]
    assert len(out) < 50_000 and "truncated" in out                                      # the output cap of the runner
    r = await run(box, "ulimit -v")
    assert r["ok"] and str(box.ctx.sandbox.memory_mb * 1024) in r["output"]               # the memory limit is set in the sandbox


async def test_the_permission_engine_still_comes_first(box):
    box.ctx.perms.mode = "read_only"
    r = await run(box, "echo hi")
    assert not r["ok"] and "Permission denied" in r["output"] and "sandbox" not in r                # nothing ran, nothing was sandboxed
    box.ctx.perms.mode = "trusted"
    r = await run(box, "sudo ls")
    assert not r["ok"] and r["output"].startswith("Blocked: this command is never allowed")      # blocked stays blocked


async def test_execute_code_runs_in_the_sandbox_too(box):
    box.ctx.allowed = None
    r = await box.call("execute_code", code=f"import os\nprint(os.path.exists({str(box.secret)!r}), os.environ.get('HOME'))\nprint(read_file('x.txt')['ok'] if False else 'tool-ok')")
    assert r["ok"], r["output"]
    assert "False /tmp/home" in r["output"] and "tool-ok" in r["output"]
    assert any(e["type"] == "sandbox" and "execute_code" in e["command"] for e in box.events)


async def test_it_fails_closed_when_bubblewrap_is_missing_and_says_how_to_install_it(box, monkeypatch):
    real_which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda n, *a, **k: None if n == "bwrap" else real_which(n, *a, **k))
    box.ctx.sandbox = sbx.Sandbox(str(box.proj))                                         # (a new one: the check of the other one is remembered for a minute)
    r = await run(box, "touch ran.txt")                                                 # AC5
    assert not r["ok"] and r["output"].startswith("Blocked: The sandbox cannot start") and "sudo apt install bubblewrap" in r["output"] and "ZEUS_SANDBOX=off" in r["output"]
    assert not (box.proj / "ran.txt").exists()                                          # it did not run, and nothing fell back by itself
    assert (await box.call("execute_code", code="print(1)"))["output"].startswith("Blocked: The sandbox cannot start")


def test_the_owner_can_switch_it_off_and_nothing_else_does(monkeypatch):
    monkeypatch.delenv("ZEUS_SANDBOX", raising=False)
    assert sbx.backend_from(None) == "bwrap" and sbx.backend_from("garbage") == "bwrap" and sbx.backend_from("bwrap") == "bwrap"
    assert sbx.backend_from("off") == "off"
    monkeypatch.setenv("ZEUS_SANDBOX", "off")
    assert sbx.backend_from("bwrap") == "off"


def test_the_setting_is_kept_and_validated(client):
    assert client.get("/api/settings").json()["sandbox"] in ("bwrap", "off")
    assert client.put("/api/settings", json={"sandbox": "docker"}).status_code == 400
    r = client.put("/api/settings", json={"sandbox": "off"}).json()
    assert r["sandbox"] == "off" or os.environ.get("ZEUS_SANDBOX")                         # (an environment value wins)
    assert client.put("/api/settings", json={"sandbox": "bwrap"}).status_code == 200


def test_the_forwarders_are_standard_library_only():
    text = (Path(sbx.__file__).parent / "sandbox_forward.py").read_text()
    assert set(l.split()[1].split(".")[0] for l in text.splitlines() if l.startswith(("import ", "from "))) <= {"os", "socket", "sys", "threading"}
