"""Request bodies of the HTTP API (pydantic)."""
from __future__ import annotations

from pydantic import BaseModel, Field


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


class OrchSetup(BaseModel):
    request: str | None = Field(None, max_length=6000)        # what to build (the input of stage 1)
    models: dict[str, str] | None = None                       # role (planning | coding | review) -> model
    test_command: str | None = Field(None, max_length=300)     # how verification runs the tests (blank: detected)
    auto_proceed: bool | None = None                           # true: approve each finished stage and start the next one by itself; false: wait for your approval


class OrchWorkspace(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000)        # the folder that holds the Orchestrator's projects


class OrchPipeline(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)          # a new pipeline in a project


class OrchProject(BaseModel):
    workspace: str | None = Field(None, max_length=1000)         # which workspace folder a new project goes in (the first one when blank)
    name: str | None = Field(None, max_length=120)               # create a new project folder with this name in the workspace...
    path: str | None = Field(None, max_length=1000)              # ...or open this folder (inside the workspace) as an Orchestrator project


class OrchDoc(BaseModel):
    text: str = Field(..., max_length=400_000)


class OrchRun(BaseModel):
    feedback: str = Field("", max_length=4000)                 # what to change in the document of this stage


class OrchChange(BaseModel):
    text: str = Field(..., min_length=3, max_length=4000)
    from_stage: int | None = Field(None, ge=1, le=7)           # the first stage the change touches (blank: chosen from the wording); it and every later stage need doing again


class OsAction(BaseModel):
    path: str = Field("", max_length=1000)                       # relative to the project; empty: the project folder itself
    action: str = Field(..., pattern="^(open|reveal|app)$")      # open: default application | reveal: show in the file manager | app: open with `app`
    app: str | None = Field(None, max_length=140)                # a desktop id from the list of applications for the file


class FsOp(BaseModel):
    op: str = Field(..., pattern="^(delete|rename|create_file|create_folder)$")
    path: str = Field(..., min_length=1, max_length=1000)        # the item (delete, rename) or the new item (create_*)
    to: str | None = Field(None, max_length=255)                 # rename: the new name (not a path)
