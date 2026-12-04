"""The launch check of the debugger: after a fix it starts the project the way Launch does and sees whether it comes up, so "fixed" means "ran", not "should run". A web server must answer on its
port, a terminal or window program must stay up (or end with success) for a few seconds, a page must exist. The program is stopped again afterwards. Pure of the model; it only runs the command."""
from __future__ import annotations

import asyncio
import os
import signal
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..toolchain.permissions import classify_command
from . import launch as launcher
from ..toolchain import sandbox as sbx
from ..toolchain.sandbox_net import PortPublisher
from . import portguard


def _stop(proc: subprocess.Popen) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            return
        try:
            proc.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            continue


def _probe(url: str) -> tuple[bool, str]:
    """(answered, what): any HTTP answer below 500 counts as up; a 5xx is the program's own failure."""
    try:
        with urllib.request.urlopen(url, timeout=4) as r:
            return True, f"GET {url} answered {r.status}"
    except urllib.error.HTTPError as e:
        return e.code < 500, f"GET {url} answered {e.code}"
    except (OSError, ValueError) as e:
        return False, f"GET {url} failed: {e}"


async def check(root: Path, override: dict | None = None, seconds: float = 20.0, sandbox: sbx.Sandbox | None = None) -> dict:
    """{"ok": bool | None, "kind", "command", "detail", "output"}; ok is None when there is nothing to run (the project is not a program Zeus-Agent can start)."""
    plan = launcher.detect(root, override)
    kind, command = plan["kind"], plan.get("command") or ""
    out = {"ok": None, "kind": kind, "command": command, "detail": plan["why"], "output": ""}
    if kind == "unknown":
        return out
    if kind == "static":
        page = Path(plan["url"]) if plan.get("url") else None
        out.update(ok=bool(page and page.is_file()), detail=f"the page {page} " + ("exists" if page and page.is_file() else "is missing"))
        return out
    if not command or classify_command(command) == "blocked":
        return {**out, "detail": "no command to run, or one that is never allowed"}
    gone = launcher.missing_file(root, command)
    if gone:
        return {**out, "ok": False, "detail": f"{gone} was not found, so there is nothing to run"}
    env = {**os.environ, **({"PORT": str(plan["port"])} if plan.get("port") else {})}
    freed = await portguard.free(root, plan["port"]) if kind == "web" and plan.get("port") else ""      # the project's own earlier service on this port is stopped first
    if freed.startswith("Port "):
        return {**out, "ok": False, "detail": freed, "output": ""}
    if freed:
        out["detail"] = freed
    splan = pub = None
    argv = ["bash", "-lc", command]
    if sandbox is not None and sandbox.active:                                         # the check runs the program the way Launch does: in the sandbox, its one port published
        try:
            splan = sandbox.plan(command, network="publish" if kind == "web" and plan.get("port") else "off", publish_port=plan.get("port") if kind == "web" else None, x11=kind == "desktop", login=True)
        except sbx.SandboxError as e:
            return {**out, "ok": False, "detail": str(e)[:300], "output": "", "sandbox_unavailable": True}
        argv, env = splan.argv, splan.env
        if kind == "web" and plan.get("port"):
            pub = PortPublisher(splan.dir / "pub" / "pub.sock", plan["port"])
            try:
                await pub.start()
            except OSError as e:
                splan.cleanup()
                return {**out, "ok": False, "detail": f"port {plan['port']} is already in use on this computer ({e})", "output": ""}
    with tempfile.TemporaryFile() as logf:
        proc = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)

        def tail() -> str:
            logf.seek(0)
            return logf.read().decode(errors="replace")[-1500:]
        try:
            end = time.monotonic() + (seconds if kind == "web" and plan.get("port") else min(seconds, 6.0))
            while time.monotonic() < end:
                code = proc.poll()
                if code is not None:
                    ok = code == 0 and kind != "web"
                    return {**out, "ok": ok, "detail": f"the program ended with exit {code}" + ("" if ok else (" before it answered on port %s" % plan["port"] if kind == "web" and plan.get("port") else "")), "output": tail()}
                if kind == "web" and plan.get("port"):
                    if pub is not None:
                        listening = await pub.upstream_up()                             # (the relay in the sandbox reaches the server)
                    else:
                        try:
                            socket.create_connection(("127.0.0.1", plan["port"]), timeout=0.3).close()      # (closed before the request: a one-thread server would wait on this connection)
                        except OSError:
                            listening = False
                        else:
                            listening = True
                    if listening:
                        ok, what = await asyncio.to_thread(_probe, plan["url"])
                        return {**out, "ok": ok, "detail": f"it listens on port {plan['port']}; {what}" + (f" ({freed})" if freed else ""), "output": "" if ok else tail()}
                await asyncio.sleep(0.3)
            if kind == "web" and plan.get("port"):
                return {**out, "ok": False, "detail": f"nothing answered on port {plan['port']} after {int(seconds)} seconds", "output": tail()}
            return {**out, "ok": True, "detail": "the program started and kept running", "output": tail()}
        finally:
            _stop(proc)
            if pub is not None:
                await pub.stop()
            if splan is not None:
                splan.cleanup()
