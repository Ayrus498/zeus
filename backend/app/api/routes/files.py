"""Files as the user handles them in the file tree: showing a project's web pages in the Browser tool, opening a file with the system (file manager, default or
another application), creating, renaming and deleting. Every action is the user's own click, so no approval card; the same safety rules apply as for the agent:
inside the project only, never in .zeus, not in read-only mode."""
from __future__ import annotations

import mimetypes
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from ...core import config
from ...system import fileops
from ...toolchain.engine import _resolve_write
from ...toolchain.permissions import PathViolation
from ..guards import require_local_caller
from ..schemas import FsOp, OsAction

# A project's page runs in the Browser tool with no more rights than any web page: its own scripts work, but it is a separate origin, so it cannot call Zeus-Agent's API.
SERVE_HEADERS = {"Content-Security-Policy": "sandbox allow-scripts allow-forms allow-popups allow-modals allow-downloads", "X-Content-Type-Options": "nosniff",
                 "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
BAD_NAME = re.compile(r'[/\\\x00]|^\.\.?$')


def router(ctx) -> APIRouter:
    r = APIRouter()
    sessions, projects, activity, proj_or_404 = ctx.sessions, ctx.projects, ctx.activity, ctx.proj_or_404

    def root_of_session(sid: int) -> Path:
        s = sessions.get(sid)
        if not s:
            raise HTTPException(404, "unknown session")
        proj = projects.get(s["project_id"])
        return config.chat_workspace(sid) if proj["scratch"] else Path(proj["path"])

    def target(proj: dict, rel: str, must_exist: bool = True) -> Path:
        if proj["scratch"]:
            raise HTTPException(400, "This conversation has no folder.")
        try:
            p = _resolve_write(proj["path"], rel) if rel else Path(proj["path"]).resolve()
        except PathViolation as e:
            raise HTTPException(400, str(e))
        if must_exist and not p.exists():
            raise HTTPException(404, "not found")
        return p

    @r.get("/api/sessions/{sid}/serve/{path:path}")
    async def serve(sid: int, path: str, request: Request):
        """A file of the conversation's project (or of its own folder when it has none), for the Browser tool: HTML pages and the files they refer to."""
        require_local_caller(request)
        root = root_of_session(sid)
        try:
            p = _resolve_write(root, path) if path else root
        except PathViolation as e:
            raise HTTPException(403, str(e))
        if p.is_dir():
            p = p / "index.html"
        if not p.is_file():
            raise HTTPException(404, "not found")
        if p.stat().st_size > 50 * 1024 * 1024:
            raise HTTPException(413, "file too large")
        mt = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        return FileResponse(p, media_type=mt, headers=SERVE_HEADERS)

    @r.get("/api/projects/{pid}/os/apps")
    async def os_apps(pid: int, request: Request, path: str = ""):
        require_local_caller(request)
        return {"apps": fileops.apps_for(target(proj_or_404(pid), path))}

    @r.post("/api/projects/{pid}/os")
    async def os_action(pid: int, b: OsAction, request: Request):
        require_local_caller(request)
        p = target(proj_or_404(pid), b.path)
        try:
            if b.action == "open":
                fileops.open_default(p)
            elif b.action == "reveal":
                fileops.reveal(p)
            else:
                fileops.open_with(p, b.app or "")
        except ValueError as e:
            raise HTTPException(400, str(e))
        except RuntimeError as e:
            raise HTTPException(501, str(e))
        return {"ok": True}

    @r.post("/api/projects/{pid}/fs")
    async def fs_op(pid: int, b: FsOp, request: Request):
        require_local_caller(request)
        proj = proj_or_404(pid)
        if proj["permission_mode"] == "read_only":
            raise HTTPException(403, "This project is in read-only mode. Change the permission mode to change files.")
        root = Path(proj["path"]).resolve()
        if b.op in ("create_file", "create_folder"):
            p = target(proj, b.path, must_exist=False)
            if p == root:
                raise HTTPException(400, "choose a name")
            if p.exists():
                raise HTTPException(409, f"{p.name} already exists")
            if b.op == "create_folder":
                p.mkdir(parents=True)
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("", encoding="utf-8")
                activity.record_change(None, pid, str(p.relative_to(root)), "create", None, "")
            return {"ok": True, "path": str(p.relative_to(root))}
        p = target(proj, b.path)
        if p == root or p.relative_to(root).parts[:1] == (".git",):
            raise HTTPException(400, "The project folder and .git cannot be changed from here.")
        rel = str(p.relative_to(root))
        if b.op == "rename":
            name = (b.to or "").strip()
            if not name or BAD_NAME.search(name):
                raise HTTPException(400, "Use a plain name, without slashes.")
            dest = target(proj, str((p.parent / name).relative_to(root)), must_exist=False)
            if dest.exists():
                raise HTTPException(409, f"{name} already exists")
            p.rename(dest)
            return {"ok": True, "path": str(dest.relative_to(root))}
        before = None
        if p.is_file() and p.stat().st_size <= config.MAX_FILE_BYTES:
            data = p.read_bytes()
            before = data.decode("utf-8", errors="replace") if b"\x00" not in data[:4096] else None
        trashed = fileops.trash(p)
        if before is not None:
            activity.record_change(None, pid, rel, "delete", before, None)
        return {"ok": True, "path": rel, "trashed": trashed}

    return r
