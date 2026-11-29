"""Request bodies of the HTTP API (pydantic)."""
from __future__ import annotations

from pydantic import BaseModel


class ResetBody(BaseModel):
    confirm: str = ""
    items: list[str] = []

class MemoryBody(BaseModel):
    text: str

class NoteBody(BaseModel):
    note: str

class AddProject(BaseModel):
    path: str

class CreateProject(BaseModel):
    parent: str
    name: str

class PermUpdate(BaseModel):
    mode: str
    custom: dict | None = None

class SessionCreate(BaseModel):
    project_id: int | None = None      # None: a chat with no folder yet
    title: str | None = None
    model: str | None = None
    num_ctx: int | None = None
    agent: str | None = None            # slug of a saved agent (persona) to start the chat with

class SessionFolder(BaseModel):
    project_id: int | None = None       # an existing project...
    path: str | None = None             # ...or a folder to open as one; neither: no folder (the chat's own)


class SessionPatch(BaseModel):
    title: str | None = None
    model: str | None = None
    num_ctx: int | None = None

class ModelReq(BaseModel):
    model: str


class ModelLoadReq(BaseModel):
    model: str
    num_ctx: int | None = None

class UrlReq(BaseModel):
    url: str

class SaveFile(BaseModel):
    path: str
    content: str
    session_id: int | None = None
    overwrite: bool = False

class PinsUpdate(BaseModel):
    code: str | None = None
    think: str | None = None
    clear: list[str] = []

class PreviewReq(BaseModel):
    prompt: str
    last_model: str | None = None

class SettingsUpdate(BaseModel):
    ollama_url: str | None = None
    default_model: str | None = None
    default_num_ctx: int | None = None


class KitItemIn(BaseModel):
    """An agent or a skill to save (see workspace/agentkit.py)."""
    scope: str = "user"                 # 'user' (every project) or 'project'
    project_id: int | None = None
    name: str
    description: str = ""
    instructions: str
    model: str | None = None            # agents only
    tools: list[str] = []               # agents only
    overwrite: bool = False
