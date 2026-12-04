"""The objects every router shares, built once per application.

Nothing here is a route. `ApiContext` creates the database, the managers, the agent and the model provider in the order the application needs them, and offers the
small helpers that several routers use (`runtime`, `proj_or_404`, `record_state`, ...). Each router in `routes/` receives it as `router(ctx)` and binds only the
names it uses, so a router's first lines say exactly what it depends on.
"""
from __future__ import annotations

import os
import signal
import asyncio
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request

from ..agents.engine import AgentEngine
from ..orchestrator import portguard
from ..agents.mission import MissionRunner
from ..agents.router import AutoRouter
from ..agents.usagelog import UsageLog
from ..core import config
from ..core.database import Database
from ..modelconnectors.downloads import DownloadManager
from ..modelconnectors.loader import ModelLoader
from ..modelconnectors.ollama.provider import OllamaProvider
from ..modelhub import arena
from ..system.about import about as about_info
from ..toolchain.engine import ToolEngine
from ..toolchain.permissions import PermissionManager, parse_custom
from ..toolchain.runner import Runner
from ..workspace import layout
from ..workspace.eventlog import EventLog
from ..workspace.projects import ProjectError, ProjectManager
from ..workspace.activity import Activity
from ..workspace.runtime import SessionRuntime
from ..workspace.sessions import SessionManager
from ..workspace.state import StateStore
from ..workspace.zeusdir import ZeusFiles


class ApiContext:
    def __init__(self, app: FastAPI, db_path=None):
        self.app = app
        self.db = db = Database(db_path or config.DB_PATH)
        self.projects, self.sessions, self.activity = ProjectManager(db), SessionManager(db), Activity(db)
        self.runner, self.tools = Runner(), ToolEngine()
        self.downloads = DownloadManager(db)
        self.zfiles = zfiles = ZeusFiles(db)
        self.restored = zfiles.restore_home()          # settings from ~/.zeus; the conversations of each known folder and of the chats with no folder
        self.projects.prune_missing()                  # a folder that was deleted is forgotten, with its conversations here (the index follows the folders)
        self.projects.backfill_kinds()                 # projects that already have a pipeline are Orchestrator projects
        self.sessions.files = zfiles
        db.on_recreated = zfiles.restore_home
        self.loader = ModelLoader()
        self.usage = UsageLog(db)
        self.ollama = OllamaProvider(db.get_setting("ollama_url", config.DEFAULT_OLLAMA))
        self.state_store = StateStore()
        self.runtimes: dict[int, SessionRuntime] = {}
        self.launches: dict[str, dict] = {}            # programs started by the Orchestrator's Launch button (api/routes/orchestrator/launching.py), stopped when the app closes
        portguard.LAUNCHES = self.launches                                           # (Verification stops a Launch program that still holds the project's port)
        self.agent = AgentEngine(db, self.ollama, self.tools)
        self.agent.on_change = zfiles.schedule
        self.auto = AutoRouter(db, lambda: self.ollama)
        self.agent.router = self.auto
        self.mission_runner = MissionRunner(db, self.agent)
        app.state.db, app.state.runtimes, app.state.projects, app.state.zfiles, app.state.downloads = db, self.runtimes, self.projects, zfiles, self.downloads
        app.state.agent_background = self.agent.background
        zfiles.write_home()

    # ------------------------------------------------------------------ helpers used by several routers
    def provider(self) -> OllamaProvider:
        """The Ollama provider. Its address can be changed in Settings while the app runs (`provider().base_url = ...`)."""
        return self.ollama

    @staticmethod
    def client_of(request: Request) -> str:
        return "cli" if request.headers.get("x-zeus-client") == "cli" else "gui"

    def record_state(self, sid: int | None = None, client: str | None = None) -> None:
        """Remember which conversation, project and model was last used (~/.zeus/state.json)."""
        try:
            doc: dict = {"client": client} if client else {}
            sess = self.sessions.get(sid) if sid else None
            if sess:
                proj = self.projects.get(sess["project_id"])
                doc.update({"model": sess["model"], "num_ctx": sess["num_ctx"], "permission_mode": proj["permission_mode"],
                            "project": {"path": proj["path"], "name": proj["name"]}, "session": {"uid": sess["uid"], "id": sess["id"], "title": sess["title"]}})
            self.state_store.write(doc)
        except Exception:  # noqa: BLE001 - remembering is a convenience; never break the request
            pass

    @staticmethod
    def project_perms(proj: dict) -> PermissionManager:
        return PermissionManager(proj["permission_mode"], parse_custom(proj["custom_permissions"]))

    def runtime(self, sid: int) -> SessionRuntime:
        if sid not in self.runtimes:
            s = self.sessions.get(sid)
            if not s:
                raise HTTPException(404, "unknown session")
            rt = self.runtimes[sid] = SessionRuntime(sid, self.project_perms(self.projects.get(s["project_id"])))
            if layout.valid_uid(s.get("uid")):
                rt.log = EventLog(s["uid"], lambda: self.event_file(sid), lambda: os.environ.get("ZEUS_EVENT_LOG", "").lower() != "off" and self.db.get_setting("event_log") != "off")
        return self.runtimes[sid]

    def event_file(self, sid: int) -> Path:
        """Where a conversation's event log is now: with its folder (chat or Orchestrator), or in the tool's home for a chat that has no folder. Follows the conversation when it moves."""
        s = self.sessions.get(sid)
        p = self.projects.get(s["project_id"])
        if layout.is_scratch(p["path"]):
            return layout.folderless_events(s["uid"], self.zfiles.home)
        return layout.events_file(p["path"], s.get("scope") or "chat", s["uid"])

    async def release(self) -> dict:
        """Give back what the app holds, when it closes: stop the running answers and commands, and unload from GPU/VRAM/RAM the models it loaded.
        Safe to call twice (the second finds nothing left)."""
        import asyncio
        stopped = 0
        for rt in list(self.runtimes.values()):
            rt.reject_all()
            if rt.task and not rt.task.done():
                rt.task.cancel()
                stopped += 1
        self.runner.cancel_all()
        for info in list(self.launches.values()):                                       # servers started by Launch go with the app
            try:
                os.killpg(info["proc"].pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                pass
            if info.get("publisher"):                                                   # the port a sandboxed server was published on is given back too
                try:
                    await info["publisher"].stop()
                except Exception:  # noqa: BLE001
                    pass
            if info.get("plan"):
                info["plan"].cleanup()
        self.launches.clear()
        try:
            unloaded = await asyncio.wait_for(self.ollama.release(), 15)
        except Exception:  # noqa: BLE001 - closing must never hang or fail on this
            unloaded = []
        return {"stopped": stopped, "unloaded": unloaded}

    def proj_or_404(self, pid: int) -> dict:
        try:
            return self.projects.get(pid)
        except ProjectError as e:
            raise HTTPException(404, str(e))

    async def arena_context(self, refresh: bool = False):
        """The Arena data and this machine's hardware profile (used by the benchmarks)."""
        data = await arena.fetch(self.db, force=refresh)
        info = await asyncio.get_running_loop().run_in_executor(None, about_info, None)
        return data, arena.hardware_profile(info, data)
