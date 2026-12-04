"""Orchestrator projects: opening, creating, moving between the chat and the Orchestrator, deleting; removing a pipeline."""
from __future__ import annotations

import json
from pathlib import Path
import shutil

from fastapi import HTTPException, Request

from ....core import config
from ....orchestrator.state import MAIN, Store, list_pipelines, remove_pipeline
from ....workspace.projects import ProjectError
from ...guards import require_local_caller
from ...schemas import OrchProject


def mount(r, o) -> None:
    ctx, db, projects, stop_launch = o.ctx, o.db, o.projects, o.stop_launch

    # ------------------------------------------------------------------ the two kinds of project: any folder can be opened, there are no workspace folders
    def listing() -> dict:
        """The Orchestrator projects (with their pipelines) and the normal projects that could join them."""
        orch = projects.list("orchestrator")
        for p in orch:
            p["pipelines"] = list_pipelines(p["path"])
        return {"projects": orch, "candidates": [p for p in projects.list("chat") if not p.get("scratch")]}

    def created() -> set[str]:
        """Folders the Orchestrator itself made with New project: the only ones "delete the folder too" may remove."""
        try:
            return {p for p in json.loads(db.get_setting("orchestrator_created") or "[]") if isinstance(p, str)}
        except ValueError:
            return set()

    def set_created(paths: set[str]) -> None:
        db.set_setting("orchestrator_created", json.dumps(sorted(paths)[-500:]))

    def unsafe_to_delete(path: Path, pid: int) -> str:
        """Why a project's folder must not be deleted with the project ("" when it may be): you asked for it by ticking the box, so any Orchestrator project folder may go, but never a link, the
        home folder or a folder above it, Zeus-Agent's own data, a folder that holds another project, or a folder that is not an Orchestrator project folder at all."""
        if path.is_symlink():
            return "it is a link"
        p = path.resolve()
        home = Path.home().resolve()
        if p == home or p in home.parents or len(p.parts) < 4:
            return "it is your home folder, or above it, or too close to the root"
        data = config.DATA_DIR.resolve()
        if p == data or data in p.parents or p in data.parents:
            return "it holds Zeus-Agent's own data"
        if not ((p / ".zeus").is_dir() or str(p) in created()):
            return "it has no .zeus folder and was not made here, so it does not look like an Orchestrator project"
        for other in projects.list():
            q = Path(other["path"]).resolve()
            if other["id"] != pid and (q == p or p in q.parents):
                return f"it holds another project ({other['name']})"
        return ""

    @r.get("/api/orchestrator/projects")
    async def get_projects():
        """The Orchestrator projects and the normal projects that could become one (any folder you opened, from any location)."""
        return listing()

    @r.post("/api/orchestrator/projects")
    async def add_orchestrator_project(b: OrchProject, request: Request):
        """A new Orchestrator project: a new folder `name` inside the folder `parent` (any folder you can write to), or an existing folder `path` from any location."""
        require_local_caller(request)
        try:
            if b.name:
                if not b.parent:
                    raise HTTPException(400, "Choose the folder the new project is created in.")
                p = projects.create(b.parent, b.name.strip(), "orchestrator")
                set_created(created() | {str(Path(p["path"]).resolve())})
            elif b.path:
                p = projects.add(b.path, "orchestrator")
                if p["kind"] != "orchestrator":                                                   # it was a normal project: this is the same as adopting it
                    projects.set_kind(p["id"], "orchestrator")
                    p = projects.get(p["id"])
            else:
                raise HTTPException(400, "Give a name for a new project or a folder to open.")
        except ProjectError as e:
            raise HTTPException(400, str(e))
        ctx.zfiles.restore_project(p)
        ctx.zfiles.write_home()
        return {"project": p, **listing()}

    @r.post("/api/orchestrator/projects/{pid}/adopt")
    async def adopt(pid: int, request: Request):
        """A normal project becomes an Orchestrator project; it then leaves the normal project list."""
        require_local_caller(request)
        proj = ctx.proj_or_404(pid)
        if proj["scratch"]:
            raise HTTPException(400, "A chat without a folder is not a project.")
        projects.set_kind(pid, "orchestrator")
        ctx.zfiles.write_home()
        return listing()

    def any_running(path: str) -> bool:
        for pl in list_pipelines(path):
            sid = Store(path, pl["id"]).load().get("session_id")
            if sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running:
                return True
        return False

    @r.post("/api/orchestrator/projects/{pid}/release")
    async def release(pid: int, request: Request):
        """An Orchestrator project goes back to the normal projects (its documents and pipeline state stay in the folder)."""
        require_local_caller(request)
        proj = ctx.proj_or_404(pid)
        if any_running(proj["path"]):
            raise HTTPException(409, "A stage is running; wait for it to finish or stop it first.")
        projects.set_kind(pid, "chat")
        ctx.zfiles.write_home()
        return listing()

    @r.delete("/api/orchestrator/projects/{pid}")
    async def delete_project(pid: int, request: Request, delete_files: bool = False):
        """Delete an Orchestrator project: it is forgotten here (its conversations and the record of its pipelines), stopped first when it was launched. Its folder stays on disk, unless
        `delete_files` is true: then the folder is removed too, which is only allowed for a folder the Orchestrator itself created with New project (never a folder you opened, a link, or a folder with a run in it)."""
        require_local_caller(request)
        proj = ctx.proj_or_404(pid)
        if proj["kind"] != "orchestrator":
            raise HTTPException(400, "This is not an Orchestrator project.")
        if any_running(proj["path"]):
            raise HTTPException(409, "Something is running in this project; stop it first.")
        path = Path(proj["path"])
        if delete_files:
            why = unsafe_to_delete(path, pid)
            if why:
                raise HTTPException(409, f"The folder is not deleted ({why}). Nothing was changed: delete it in your file manager, or forget the project without its folder.")
        for key in [k for k in ctx.launches if k.startswith(f"{pid}:")]:
            stop_launch(key)
        projects.remove(pid)
        warning = ""
        if delete_files:
            set_created(created() - {str(path.resolve())})
            try:
                shutil.rmtree(path)
            except OSError as e:
                warning = f"The project was removed, but its folder could not be deleted completely: {e}"          # (still a success: the project is gone from the panel; the leftovers are named)
        ctx.zfiles.write_home()
        return {**listing(), **({"warning": warning} if warning else {})}

    # ------------------------------------------------------------------ pipelines of a project
    @r.get("/api/orchestrator/{pid}/pipelines")
    async def get_pipelines(pid: int):
        proj = ctx.proj_or_404(pid)
        return {"pipelines": list_pipelines(proj["path"])}

    @r.delete("/api/orchestrator/{pid}/pipelines/{plid}")
    async def delete_pipeline(pid: int, plid: str):
        """Forget a pipeline (its state and logs; its documents stay in docs/<id>/). Not the main one, and not while it is running."""
        proj = ctx.proj_or_404(pid)
        if plid == MAIN:
            raise HTTPException(400, "The main pipeline cannot be removed.")
        if plid not in {p["id"] for p in list_pipelines(proj["path"])}:
            raise HTTPException(404, "unknown pipeline")
        sid = Store(proj["path"], plid).load().get("session_id")
        if sid and ctx.runtimes.get(sid) and ctx.runtimes[sid].running:
            raise HTTPException(409, "A stage is running; wait for it to finish or stop it first.")
        remove_pipeline(proj["path"], plid)
        return {"pipelines": list_pipelines(proj["path"])}
