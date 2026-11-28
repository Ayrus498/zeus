"""Agents and skills: list, save and delete (stored as Markdown files in <project>/.zeus or ~/.zeus, see workspace/agentkit.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ...workspace import agentkit
from ...workspace.projects import ProjectError
from ..schemas import KitItemIn


def router(ctx) -> APIRouter:
    r = APIRouter()
    projects = ctx.projects

    def project_path(project_id: int | None) -> str | None:
        """The folder of a real project; None for no project or a chat that has no folder yet."""
        if project_id is None:
            return None
        try:
            p = projects.get(project_id)
        except ProjectError:
            raise HTTPException(404, "unknown project")
        return None if p.get("scratch") else p["path"]

    @r.get("/api/kit")
    async def get_kit(project_id: int | None = None):
        path = project_path(project_id)
        return {"agents": agentkit.list_agents(path), "skills": agentkit.list_skills(path), "project": path is not None}

    def save(kind: str, b: KitItemIn):
        try:
            return agentkit.save(kind, b.scope, project_path(b.project_id), b.name, b.description, b.instructions, b.model, b.tools, b.overwrite)
        except agentkit.KitError as e:
            raise HTTPException(400, str(e))
        except OSError as e:
            raise HTTPException(500, f"could not save: {e}")

    def remove(kind: str, scope: str, slug: str, project_id: int | None):
        try:
            agentkit.delete(kind, scope, project_path(project_id), slug)
        except agentkit.KitError as e:
            raise HTTPException(404 if str(e) == "not found" else 400, str(e))
        return {"ok": True}

    @r.post("/api/agents")
    async def save_agent(b: KitItemIn):
        return save("agent", b)

    @r.post("/api/skills")
    async def save_skill(b: KitItemIn):
        return save("skill", b)

    @r.delete("/api/agents/{scope}/{slug}")
    async def delete_agent(scope: str, slug: str, project_id: int | None = None):
        return remove("agent", scope, slug, project_id)

    @r.delete("/api/skills/{scope}/{slug}")
    async def delete_skill(scope: str, slug: str, project_id: int | None = None):
        return remove("skill", scope, slug, project_id)

    return r
