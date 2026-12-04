"""Launch: run the finished project (a server, a page, a terminal or window program), in the sandbox."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import socket
import subprocess
import time

from fastapi import HTTPException, Request

from ....orchestrator import launch as launcher, portguard
from ....orchestrator.pipeline import code_fingerprint
from ....orchestrator.stages import STAGES
from ....orchestrator.state import Store
from ....system import fileops, web
from ....toolchain import sandbox as sbx
from ....toolchain.permissions import classify_command
from ....toolchain.sandbox_net import PortPublisher
from ...guards import require_local_caller
from ...schemas import OrchLaunchSet


def mount(r, o) -> None:
    ctx, launch, sandbox_for, stop_launch, store_of = o.ctx, o.launch, o.sandbox_for, o.stop_launch, o.store_of

    # ------------------------------------------------------------------ Launch: run the finished project
    def launch_key(pid: int, pipeline: str) -> str:
        return f"{pid}:{pipeline}"

    def running_launch(key: str) -> dict | None:
        info = ctx.launches.get(key)
        if info and info["proc"].poll() is not None:
            ctx.launches.pop(key, None)
            return None
        return info

    def launch_view(proj: dict, store: Store) -> dict:
        state = store.load()
        plan = launcher.detect(Path(proj["path"]), state.get("launch"))
        open_stages = [s.n for s in STAGES if state["stages"][str(s.n)]["status"] != "approved"]
        info = running_launch(launch_key(proj["id"], store.pipeline))
        return {"ready": not open_stages, "blocked": None if not open_stages else f"Launch is available when every stage is approved ({len(open_stages)} left).", "plan": plan, "describe": launcher.describe(plan),
                "override": state.get("launch") or {}, "running": {"url": info["url"], "command": info["command"], "kind": info["kind"], "pid": info["proc"].pid, "since": info["started"]} if info else None}

    async def wait_for_publisher(proc: subprocess.Popen, pub: PortPublisher, seconds: float = 25.0) -> bool:
        """The server in the sandbox is up when the relay inside it reaches it."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if proc.poll() is not None:
                return False
            if await pub.upstream_up():
                return True
            await asyncio.sleep(0.25)
        return False

    async def wait_for_port(proc: subprocess.Popen, port: int, seconds: float = 25.0) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if proc.poll() is not None:
                return False
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    return True
            except OSError:
                await asyncio.sleep(0.25)
        return False

    @r.get("/api/orchestrator/{pid}/launch")
    async def get_launch(pid: int, pipeline: str = "main"):
        """What Launch would do for this project (web server, page, terminal or window program), whether every stage is approved, and what Launch started that is still running."""
        proj, store = store_of(pid, pipeline)
        return launch_view(proj, store)

    @r.put("/api/orchestrator/{pid}/launch")
    async def set_launch(pid: int, b: OrchLaunchSet, request: Request, pipeline: str = "main"):
        """Change how the project is launched: the kind, the command, the port (or `reset` to use what is found in the project)."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        new = {} if b.reset else launcher.override_from({"kind": b.kind, "command": b.command, "port": b.port})
        if not b.reset and new.get("command") and classify_command(new["command"]) == "blocked":
            raise HTTPException(400, "That command is never allowed (sudo, rm -rf /, curl | sh...).")
        store.mutate(store.load(), lambda s: s.update(launch=new))
        store.log(f"launch settings {'reset' if b.reset else new}")
        return launch_view(proj, store)

    @r.post("/api/orchestrator/{pid}/launch")
    async def do_launch(pid: int, request: Request, pipeline: str = "main"):
        """Launch the finished project, by what it is: a web server is started and opened in your browser, a page is opened in your browser, a terminal program runs in a terminal window, a window
        program is started. It is your click, so it asks nothing more; commands that are never allowed are refused. Only when every stage is approved."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        v = launch_view(proj, store)
        if not v["ready"]:
            raise HTTPException(409, v["blocked"])
        fixed = launcher.ensure_script(Path(proj["path"]), store.load().get("launch"))        # one command that prepares the environment and starts the project (run.sh)
        if fixed and fixed != (store.load().get("launch") or {}):
            store.mutate(store.load(), lambda s: s.update(launch=fixed))
            v = launch_view(proj, store)
        plan, root, key = v["plan"], proj["path"], launch_key(proj["id"], store.pipeline)
        kind, command = plan["kind"], plan["command"]
        if kind == "unknown":
            raise HTTPException(400, plan["why"])
        if command and classify_command(command) == "blocked":
            raise HTTPException(400, "That command is never allowed (sudo, rm -rf /, curl | sh...).")
        gone = launcher.missing_file(Path(root), command) if command else None
        if gone:
            raise HTTPException(400, f"{gone} was not found, so there is nothing to run. Change the launch command with the gear next to Launch.")
        try:
            if kind == "static":
                fileops.open_default(Path(plan["url"]))
                store.log("launched: opened the page in the browser")
                return {"ok": True, "kind": kind, "opened": plan["url"]}
            if kind == "terminal":
                sb = sandbox_for(root)
                if sb is not None:                                                                  # the program runs in the sandbox (no network, only the project), in its terminal window
                    try:
                        command_run = sb.shell_line(sb.plan(command, network="off", tty=True, login=True))
                    except sbx.SandboxError as e:
                        store.log(f"launch refused: {e}")
                        raise HTTPException(503, str(e))
                else:
                    command_run = command
                term = await asyncio.to_thread(fileops.open_terminal, root, command_run)
                store.log(f"launched in {term}: {command}")
                return {"ok": True, "kind": kind, "terminal": term, "command": command}
        except RuntimeError as e:
            raise HTTPException(501, str(e))
        if not command:
            raise HTTPException(400, "There is no command to run: set one with the gear next to Launch.")
        info = running_launch(key)
        if info and info.get("fp") and info["fp"] != code_fingerprint(Path(root), store.docs_rel):       # the code changed since it started (a change request): the running copy is the OLD site
            store.log("launch: the code changed since the running copy started; restarting it")
            stop_launch(key)
            info = None
        if info and kind == "web":                                                            # already running: just open it again
            web.open_in_browser(info["url"])
            return {"ok": True, "kind": kind, "url": info["url"], "already": True}
        if info:
            stop_launch(key)
        if kind == "web" and plan.get("port"):                                                # an earlier service of this project still on the port is stopped first
            note = await portguard.free(root, plan["port"])
            if note.startswith("Port "):
                raise HTTPException(409, note)
            if note:
                store.log(note)
        logf = store.dir / "launch.log"
        store.dir.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, **({"PORT": str(plan["port"])} if plan.get("port") else {})}
        out = open(logf, "wb")
        sb, splan, pub = sandbox_for(root), None, None
        if sb is not None:                                                                         # the program runs in the sandbox; a web server's one port is published back to your browser
            web_port = plan.get("port") if kind == "web" else None
            try:
                splan = sb.plan(command, network="publish" if web_port else "off", publish_port=web_port, x11=kind == "desktop", login=True)
            except sbx.SandboxError as e:
                store.log(f"launch refused: {e}")
                raise HTTPException(503, str(e))
            if web_port:
                pub = PortPublisher(splan.dir / "pub" / "pub.sock", web_port)
                try:
                    await pub.start()
                except OSError as e:
                    splan.cleanup()
                    raise HTTPException(409, f"Port {web_port} is already in use on this computer ({e}). Stop what uses it, or change the port with the gear next to Launch.")
            proc = subprocess.Popen(splan.argv, cwd=root, env=splan.env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
            store.log(f"launched in the sandbox (bwrap, network {splan.network}): {command}")
        else:
            proc = subprocess.Popen(["bash", "-lc", command], cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
            store.log(f"launched ({kind}) without a sandbox: {command}")
        ctx.launches[key] = {"proc": proc, "url": plan.get("url"), "command": command, "kind": kind, "started": int(time.time()), "log": str(logf), "plan": splan, "publisher": pub, "fp": code_fingerprint(Path(root), store.docs_rel)}
        if kind == "web" and plan.get("port"):
            if not await (wait_for_publisher(proc, pub) if pub else wait_for_port(proc, plan["port"])):
                tail = logf.read_text(errors="replace")[-1200:] if logf.exists() else ""
                code = proc.poll()
                stop_launch(key)
                raise HTTPException(502, (f"The program stopped (exit {code}) before it answered on port {plan['port']}." if code is not None else f"Nothing answered on port {plan['port']} after 25 seconds.") + (f"\n{tail}" if tail.strip() else ""))
            target, note = plan["url"], ""
            page = next((a["url"] for a in [*plan.get("alternatives", []), launcher.detect(Path(root))] if a["kind"] == "static"), None)
            if page and await asyncio.to_thread(launcher.answers_with_data, plan["url"]):             # the server only answers with data at /: show the project's own page instead
                target, note = page, f"The server is running at {plan['url']}, but it only answers with data there (no page), so the project's own page was opened. Its pages are not served by the server."
            try:
                if target.startswith("http"):
                    web.open_in_browser(target)
                else:
                    fileops.open_default(Path(target))
            except (ValueError, RuntimeError) as e:
                raise HTTPException(501, f"The server is running at {plan['url']}, but the browser could not be opened: {e}")
            if note:
                store.log("launch: " + note)
                return {"ok": True, "kind": kind, "url": plan.get("url"), "pid": proc.pid, "command": command, "note": note}
        return {"ok": True, "kind": kind, "url": plan.get("url"), "pid": proc.pid, "command": command}

    @r.delete("/api/orchestrator/{pid}/launch")
    async def stop_launch_route(pid: int, request: Request, pipeline: str = "main"):
        """Stop what Launch started (a web server or a window program)."""
        require_local_caller(request)
        proj, store = store_of(pid, pipeline)
        stopped = stop_launch(launch_key(proj["id"], store.pipeline))
        if stopped:
            store.log("launched program stopped")
        return {"stopped": stopped, **launch_view(proj, store)}
