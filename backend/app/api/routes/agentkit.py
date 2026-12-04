"""Agents and skills: list, save and delete (stored as Markdown files in <project>/.zeus or ~/.zeus, see workspace/agentkit.py)."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from ...memory import summary as summary_mod
from ...workspace import agentkit, skillgen, skillselect
from ...workspace.projects import ProjectError
from ..schemas import KitItemIn, SkillDraftIn, SkillSettingsIn


def router(ctx) -> APIRouter:
    r = APIRouter()
    projects, db, sessions = ctx.projects, ctx.db, ctx.sessions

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
        return {"agents": agentkit.list_agents(path), "skills": agentkit.list_skills(path), "project": path is not None, "auto_skills": db.get_setting("auto_skills") != "off",
                "learning": db.get_setting("learning") != "off", "learning_last": json.loads(db.get_setting("learn_last") or "null")}

    def save(kind: str, b: KitItemIn):
        try:
            return agentkit.save(kind, b.scope, project_path(b.project_id), b.name, b.description, b.instructions, b.model, b.tools, b.overwrite, b.triggers, b.tags, b.applies_to)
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

    @r.put("/api/kit/settings")
    async def kit_settings(b: SkillSettingsIn):
        """Choose skills for each request automatically (on by default), or only when a skill is named or the model asks for one."""
        if b.auto_skills is not None:
            db.set_setting("auto_skills", "on" if b.auto_skills else "off")
        if b.learning is not None:
            db.set_setting("learning", "on" if b.learning else "off")
        ctx.zfiles.write_home()
        return {"auto_skills": db.get_setting("auto_skills") != "off", "learning": db.get_setting("learning") != "off"}

    @r.get("/api/skills/preview")
    async def preview(prompt: str, project_id: int | None = None):
        """Which skills Zeus-Agent would use for this request in this project, and why (what the Skills page's "try a prompt" box and /skills try show)."""
        path = project_path(project_id)
        skills = agentkit.list_skills(path)
        picked = skillselect.select(skills, prompt, path)
        return {"auto_skills": db.get_setting("auto_skills") != "off", "project_types": sorted(skillselect.project_types(path)), "request_types": sorted(skillselect.request_types(prompt)),
                "picked": skillselect.summary(picked)}

    @r.post("/api/skills/generate")
    async def generate(b: SkillDraftIn):
        """Draft a skill with a local model: from a description, from a conversation that went well, or both. The draft is returned for editing; nothing is saved."""
        path = project_path(b.project_id)
        sess = sessions.get(b.session_id) if b.session_id else None
        if b.session_id and not sess:
            raise HTTPException(404, "unknown conversation")
        if not b.description.strip() and not sess:
            raise HTTPException(400, "Say what the skill is for, or choose a conversation to learn it from.")
        model = (b.model or (sess or {}).get("last_model") or (sess or {}).get("model") or db.get_setting("default_model") or "").strip()
        if not model or model == "auto":
            raise HTTPException(400, "Choose a model: the skill is written by a local model.")
        transcript = ""
        if sess:
            transcript = summary_mod.render(sessions.transcript(sess["id"], 60))
        msgs = skillgen.messages(b.description, path, agentkit.list_skills(path), transcript)
        try:
            text = await ctx.agent.provider.chat_once(model, msgs, 8192, {"temperature": 0.3}, False)
        except Exception as e:  # noqa: BLE001 - Ollama down, model missing...
            raise HTTPException(502, f"The model could not write the skill: {e}")
        draft = skillgen.parse(text)
        return {"draft": draft, "warnings": skillgen.lint(draft), "model": model, "raw": text[:6000]}

    return r
