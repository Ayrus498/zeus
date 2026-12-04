"""A project's own earlier service must not block its next start. Before Verification starts the program (or Launch does), whatever of THIS project still holds its port is stopped:
the program the Launch button started, and an orphan left by an agent's earlier command (found by the port's listener: its folder or its command line is inside the project).
A listener that is not the project's is never touched; it is named in the message instead."""
from __future__ import annotations

import asyncio
import os
import signal
import socket
from pathlib import Path

LAUNCHES: dict[str, dict] = {}            # the programs the Launch button started (the API context's dict: api/context.py)


def listeners(port: int) -> set[int]:
    """The processes listening on a TCP port of this computer (from /proc; empty where /proc is not there)."""
    inodes: set[str] = set()
    for f in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            for line in Path(f).read_text().splitlines()[1:]:
                p = line.split()
                if len(p) > 9 and p[3] == "0A" and int(p[1].rsplit(":", 1)[1], 16) == port:
                    inodes.add(p[9])
        except (OSError, ValueError, IndexError):
            continue
    pids: set[int] = set()
    if not inodes:
        return pids
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            for fd in (d / "fd").iterdir():
                try:
                    t = os.readlink(fd)
                except OSError:
                    continue
                if t.startswith("socket:[") and t[8:-1] in inodes:
                    pids.add(int(d.name))
                    break
        except OSError:
            continue
    return pids


def _describe(pid: int) -> str:
    try:
        return (Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip() or f"process {pid}")[:120] + f" (pid {pid})"
    except OSError:
        return f"process {pid}"


def belongs(pid: int, root: Path) -> bool:
    """Whether a process is the project's: it runs in the project's folder, or its command line names a path inside it."""
    base = str(root.resolve())
    try:
        cwd = os.readlink(f"/proc/{pid}/cwd")
        if cwd == base or cwd.startswith(base + "/"):
            return True
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
    except OSError:
        return False
    return base + "/" in cmd or base in cmd.split("\0")


def _kill_group(pid: int) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(os.getpgid(pid), sig) if os.getpgid(pid) != os.getpgid(os.getpid()) else os.kill(pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            return
        for _ in range(20):
            try:
                os.kill(pid, 0)
            except OSError:
                return
            import time
            time.sleep(0.1)


def _in_use(port: int) -> bool:
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


async def stop_launch_info(info: dict) -> None:
    if info.get("publisher"):
        await info["publisher"].stop()
    if info.get("plan"):
        info["plan"].cleanup()
    proc = info["proc"]
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            break
        try:
            await asyncio.to_thread(proc.wait, 3)
            break
        except Exception:  # noqa: BLE001 - still running: the next signal
            continue


async def free(root: Path, port: int) -> str:
    """Make the port free for this project: "" when it was free, else what was stopped ("stopped the earlier service ..."), or why it could not be ("held by ...: not this project's")."""
    if not _in_use(port):
        return ""
    stopped: list[str] = []
    for key, info in list(LAUNCHES.items()):                                              # the Launch button's own program (its relay lives in this process)
        if f":{port}" in str(info.get("url", "")) and info["proc"].poll() is None:
            LAUNCHES.pop(key, None)
            await stop_launch_info(info)
            stopped.append(f"the program started by Launch ({info.get('command', '')[:60]})")
    me = os.getpid()
    others: list[str] = []
    for pid in sorted(listeners(port) - {me}):
        if belongs(pid, root):
            stopped.append(_describe(pid))
            await asyncio.to_thread(_kill_group, pid)
        else:
            others.append(_describe(pid))
    for _ in range(30):
        if not _in_use(port):
            break
        await asyncio.sleep(0.2)
    if not _in_use(port):
        return "Stopped the earlier service on port %d: %s." % (port, "; ".join(stopped)) if stopped else ""
    return f"Port {port} is still held by " + ("; ".join(others) if others else "another program") + (" (not this project's, so it was left running)." if others else ".")
