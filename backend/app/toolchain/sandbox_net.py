"""The host side of the sandbox's two doors (see sandbox_forward.py): an allow-listing proxy for package registries, and the publisher that lets the owner's browser reach a server running in the sandbox.
Both talk to the sandbox through unix sockets in a folder made for one command, so the sandbox itself never gets a network interface."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

REGISTRIES = ("pypi.org", "files.pythonhosted.org", "registry.npmjs.org", "registry.yarnpkg.com", "crates.io", "index.crates.io", "static.crates.io", "proxy.golang.org", "sum.golang.org")
ALLOWED_PORTS = (443, 80)


def host_allowed(host: str, allow: tuple[str, ...]) -> bool:
    h = host.lower().rstrip(".")
    return any(h == a or h.endswith("." + a) for a in allow)


async def _pipe(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await r.read(65536)
            if not data:
                break
            w.write(data)
            await w.drain()
    except (OSError, ConnectionError):
        pass
    finally:
        try:
            w.close()
        except OSError:
            pass


class RegistryProxy:
    """HTTP CONNECT only, and only to the registries (plus hosts the owner added), on ports 443 and 80. Everything else is answered 403 and remembered as a finding."""

    def __init__(self, sock_path: Path, allow: tuple[str, ...], ports: tuple[int, ...] = ALLOWED_PORTS):
        self.sock_path, self.allow, self.ports = sock_path, tuple(a.lower() for a in allow), ports
        self.denied: list[str] = []
        self.allowed: list[str] = []
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_unix_server(self._handle, path=str(self.sock_path))
        os.chmod(self.sock_path, 0o600)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def _handle(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 10)
            line = head.split(b"\r\n", 1)[0].decode("latin-1")
            method, target, _ = line.split(" ", 2)
            host, _, port = target.rpartition(":")
            if method.upper() != "CONNECT" or not host or not port.isdigit():
                raise ValueError("only CONNECT host:port is allowed")
            if not host_allowed(host, self.allow) or int(port) not in self.ports:
                self.denied.append(f"{host}:{port}")
                w.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                await w.drain()
                w.close()
                return
            ur, uw = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 15)
            self.allowed.append(f"{host}:{port}")
            w.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await w.drain()
            await asyncio.gather(_pipe(r, uw), _pipe(ur, w))
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            try:
                w.close()
            except OSError:
                pass


class PortPublisher:
    """Listens on 127.0.0.1:port on the host and relays each connection to the server inside the sandbox through the published unix socket."""

    def __init__(self, sock_path: Path, port: int):
        self.sock_path, self.port = sock_path, port
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", self.port)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def upstream_up(self) -> bool:
        """Is the server inside the sandbox answering yet? (The relay inside says so with one byte.)"""
        try:
            ur, uw = await asyncio.wait_for(asyncio.open_unix_connection(str(self.sock_path)), 2)
            ok = await asyncio.wait_for(ur.readexactly(1), 2) == b"+"
            uw.close()
            return ok
        except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            return False

    async def _handle(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        try:
            ur, uw = await asyncio.wait_for(asyncio.open_unix_connection(str(self.sock_path)), 2)
            if await asyncio.wait_for(ur.readexactly(1), 2) != b"+":
                raise OSError("the server in the sandbox is not up")
            await asyncio.gather(_pipe(r, uw), _pipe(ur, w))
        except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            try:
                w.close()
            except OSError:
                pass
