"""The two WebSockets: the agent conversation and the user's terminal."""
from __future__ import annotations

import asyncio
import os
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ...agents.engine import AgentSpec
from ...agents.mission import MAX_DOC_BYTES
from ...core import config
from ...toolchain.engine import ToolContext, ollama_tools
from ...toolchain.permissions import classify_command, parse_custom
from ...workspace import agentkit
from ...workspace.projects import ProjectError


def router(ctx) -> APIRouter:
    r = APIRouter()
    db, projects, sessions, runner, tools, agent, mission_runner, record_state, project_perms, runtime = ctx.db, ctx.projects, ctx.sessions, ctx.runner, ctx.tools, ctx.agent, ctx.mission_runner, ctx.record_state, ctx.project_perms, ctx.runtime


    def make_ctx(sid: int, proj: dict, rt) -> ToolContext:
        """The context one run uses. A chat with no folder saves its files in a folder of its own (created the first time a tool needs it, announced in the chat)."""
        ctx = ToolContext(project=proj, session_id=sid, agent="coder", perms=rt.perms, db=db, runner=runner, emit=rt.emit, request=rt.request_permission)
        if proj.get("scratch"):
            proj["workspace"] = str(config.chat_workspace(sid))             # (the agent's instructions name it from the first step)

        async def use_workspace(tool: str, args: dict) -> bool:
            ws = config.chat_workspace(sid)
            fresh = not ws.exists()
            try:
                ws.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                await rt.emit({"type": "notice", "level": "error", "text": f"Could not create the folder for this chat ({ws}): {e}. Choose a folder with the folder button under the prompt box."})
                return False
            if fresh:                                                        # said once, when the folder is made
                await rt.emit({"type": "notice", "level": "info", "text": f"No folder is selected, so this chat saves its files in {ws}. Use the folder button under the prompt box to work in a folder of your own."})
            ctx.project.update(path=str(ws), name="src", scratch=False, auto_workspace=True)           # the rest of this run works there
            return True

        ctx.workspace = use_workspace

        def save_skill(scope: str, name: str, description: str, instructions: str, triggers: str = "", tags: str = "", applies_to: str = "") -> dict:
            """The save_skill tool: the agent keeps a skill it wrote (in the project's .zeus, or for every project)."""
            try:
                return agentkit.save("skill", scope, None if ctx.project.get("scratch") else ctx.project["path"], name, description, instructions,
                                     triggers=agentkit.as_list(triggers), tags=agentkit.as_list(tags), applies_to=agentkit.as_list(applies_to))
            except agentkit.KitError as e:
                raise ValueError(str(e))

        ctx.skill_saver = save_skill

        def patch_skill(name: str, old: str, new: str) -> dict:
            """The skill_patch tool: improve a skill that exists."""
            try:
                return agentkit.patch_skill(None if ctx.project.get("scratch") else ctx.project["path"], name, old, new)
            except agentkit.KitError as e:
                raise ValueError(str(e))

        ctx.skill_patcher = patch_skill
        ctx.ask = lambda questions: rt.ask(questions, ctx.agent, proj.get("name", ""))
        ctx.skills = lambda: agentkit.list_skills(None if ctx.project.get("scratch") else ctx.project["path"])
        return ctx

    def make_spec(s: dict, proj: dict) -> AgentSpec:
        """The agent for one run: the chat's saved agent (persona, tool limits) and the skills it can load."""
        path = None if proj.get("scratch") else proj["path"]
        skills = agentkit.list_skills(path)
        agent = agentkit.get_agent(s.get("agent"), path)
        tools = ollama_tools(skills=bool(skills))
        allowed = None
        if agent and agent["tools"]:
            allowed = set(agent["tools"]) | ({"use_skill"} if skills else set())
            tools = [t for t in tools if t["function"]["name"] in allowed]
        return AgentSpec(tools=tools, persona=agentkit.persona(agent), skills_note=agentkit.skills_note(skills), allowed=allowed)

    def with_skill(text: str, slug, proj: dict) -> str:
        """/<skill> in the prompt box: the skill's instructions go in front of the request, so it works with any model."""
        sk = next((x for x in agentkit.list_skills(None if proj.get("scratch") else proj["path"]) if x["slug"] == slug), None) if slug else None
        return f"[Skill: {sk['name']}]\n{sk['instructions']}\n\n---\n{text}" if sk else text

    async def start_run(sid: int, text: str, client: str = "gui", skill: str | None = None):
        rt = runtime(sid)
        s = sessions.get(sid)
        if rt.running:
            await rt.emit({"type": "error", "message": "A run is already in progress for this session."})
            return
        if not s["model"]:
            await rt.emit({"type": "error", "message": "No model selected. Choose a model first."})
            return
        proj = projects.get(s["project_id"])
        rt.perms.mode, rt.perms.custom = proj["permission_mode"], parse_custom(proj["custom_permissions"])
        sessions.auto_title(sid, text)
        record_state(sid, client)
        ctx = make_ctx(sid, proj, rt)
        spec = make_spec(s, proj)
        run_text = with_skill(text, skill, proj)

        async def job():
            try:
                await agent.run(ctx, sessions.get(sid), run_text, spec)
            except asyncio.CancelledError:
                rt.reject_all()
                await rt.emit({"type": "run_end", "status": "stopped"})
            except Exception:
                pass  # already reported via 'error' event

        rt.task = asyncio.create_task(job())

    async def start_mission(sid: int, m: dict):
        rt = runtime(sid)
        s = sessions.get(sid)
        if rt.running:
            await rt.emit({"type": "error", "message": "A run is already in progress for this session."})
            return
        if not s["model"]:
            await rt.emit({"type": "error", "message": "No model selected. Choose a model first."})
            return
        name = re.sub(r"[^\w .()+-]", "_", os.path.basename(str(m.get("name") or "mission.md")))[:120] or "mission.md"
        content = str(m.get("content") or "")
        if not name.lower().endswith((".md", ".markdown")):
            await rt.emit({"type": "error", "message": "Only Markdown (.md) documents can be attached."})
            return
        if not content.strip() or len(content.encode("utf-8")) > MAX_DOC_BYTES:
            await rt.emit({"type": "error", "message": f"The document is empty or larger than {MAX_DOC_BYTES // 1000} KB."})
            return
        proj = projects.get(s["project_id"])
        rt.perms.mode, rt.perms.custom = proj["permission_mode"], parse_custom(proj["custom_permissions"])
        ctx = make_ctx(sid, proj, rt)

        async def job():
            try:
                await mission_runner.run(ctx, sessions.get(sid), name, content, str(m.get("note") or "")[:4000],
                                         int(m.get("max_rounds") or 5), "think" if m.get("verifier") == "think" else "same")
            except asyncio.CancelledError:
                rt.reject_all()
                await rt.emit({"type": "run_end", "status": "stopped"})
            except Exception:
                pass  # already reported via 'error' event

        rt.task = asyncio.create_task(job())

    @r.websocket("/ws/sessions/{sid}")
    async def ws_session(ws: WebSocket, sid: int):
        await ws.accept()
        if not sessions.get(sid):
            await ws.close(4404)
            return
        rt = runtime(sid)
        rt.subscribers.add(ws)
        await ws.send_json({"type": "state", "session_id": sid, "running": rt.running,
                            "pending": [r for _, r in rt.pending.values()]})
        try:
            while True:
                m = await ws.receive_json()
                t = m.get("type")
                if t == "prompt" and str(m.get("content", "")).strip():
                    await start_run(sid, m["content"].strip(), "cli" if ws.query_params.get("client") == "cli" else "gui", m.get("skill"))
                elif t == "mission":
                    await start_mission(sid, m)
                elif t == "stop" and rt.running:
                    rt.reject_all()
                    runner.cancel_all()
                    rt.task.cancel()
                elif t == "permission_response":
                    rt.respond(m.get("id", ""), m.get("decision", "reject"))
        except WebSocketDisconnect:
            pass
        finally:
            rt.subscribers.discard(ws)

    @r.websocket("/ws/terminal/{pid}")
    async def ws_terminal(ws: WebSocket, pid: int):
        await ws.accept()
        try:
            proj = projects.get(pid)
        except ProjectError:
            await ws.close(4404)
            return
        lock = asyncio.Lock()

        async def send(ev):
            try:
                async with lock:
                    await ws.send_json(ev)
            except Exception:
                pass

        tasks: set[asyncio.Task] = set()
        try:
            while True:
                m = await ws.receive_json()
                if m.get("type") == "run":
                    cmd = str(m.get("command", "")).strip()
                    proj = projects.get(pid)
                    pm = project_perms(proj)
                    action = classify_command(cmd)
                    if not cmd:
                        continue
                    if action == "blocked" or pm.policy_for("run_command") == "deny":
                        await send({"type": "command_denied", "command": cmd,
                                    "reason": "blocked command" if action == "blocked" else "read-only mode forbids commands"})
                        continue
                    # A command typed by the user in the terminal panel is their own explicit action.
                    ctx = ToolContext(project=proj, session_id=None, agent="user", perms=pm, db=db, runner=runner, emit=send, request=None)
                    t = asyncio.create_task(tools.run_approved_command(ctx, cmd, int(m.get("timeout") or config.COMMAND_TIMEOUT)))
                    tasks.add(t); t.add_done_callback(tasks.discard)
                elif m.get("type") == "cancel":
                    runner.cancel(m.get("run_id", ""))
        except WebSocketDisconnect:
            pass
        finally:
            for t in tasks:
                t.cancel()

    return r
