"""Where Zeus-Agent keeps things on disk: one place that knows every path, so the rest of the code never builds one by hand.

  ~/.zeus/                          the TOOL's own folder: its settings, skills, agents and memory about you. Deleted when Zeus-Agent is uninstalled.
      settings.json  state.json  memories/  skills/  agents/
      chat/<session id>/            a conversation that has no folder (yet): session.json, usage.jsonl
  <project folder>/.zeus/           everything about that folder, so it travels with the folder and disappears with it
      project.json  README.md  .gitignore  memory.md  skills/  agents/
      chat/sessions/<id>.json       conversations of the chat      chat/usage/<id>.jsonl           their token usage
      orchestrator/                 the Orchestrator: state.json, console, runs, pipelines/...
      orchestrator/sessions/<id>.json   the Orchestrator's conversations     orchestrator/usage/<id>.jsonl
  ~/.local/share/zeus/zeus.db       an index of the above (a cache: it can be lost and is rebuilt from the folders as they are opened)

A conversation belongs to a *scope*: "chat" or "orchestrator". The `<id>` is the session's uid (32 hex), the same in every Zeus-Agent environment, unlike the database's counting number.
Older versions kept `<project>/.zeus/sessions/` and `<project>/.zeus/usage/`; `legacy_*` name those so they can be moved."""
from __future__ import annotations

import os
import re
from pathlib import Path

from ..core import config

SCOPES = ("chat", "orchestrator")
UID_RE = re.compile(r"^[0-9a-f]{32}$")


def tool_home() -> Path:
    """~/.zeus (or ZEUS_HOME)."""
    return Path(os.environ.get("ZEUS_HOME") or (Path.home() / ".zeus"))


def is_scratch(path: str | Path) -> bool:
    """Is this the hidden "no folder yet" project that holds conversations without a folder?"""
    try:
        return Path(path).resolve() == config.SCRATCH_DIR.resolve()
    except OSError:
        return False


def valid_uid(uid: str | None) -> bool:
    return bool(uid and UID_RE.match(uid))


def project_dir(project_path: str | Path) -> Path:
    return Path(project_path) / ".zeus"


def scope_dir(project_path: str | Path, scope: str) -> Path:
    return project_dir(project_path) / (scope if scope in SCOPES else "chat")


def session_file(project_path: str | Path, scope: str, uid: str) -> Path:
    return scope_dir(project_path, scope) / "sessions" / f"{uid}.json"


def usage_file(project_path: str | Path, scope: str, uid: str) -> Path:
    return scope_dir(project_path, scope) / "usage" / f"{uid}.jsonl"


def events_file(project_path: str | Path, scope: str, uid: str) -> Path:
    """The current event log of a conversation (workspace/eventlog.py); its closed segments are beside it."""
    return scope_dir(project_path, scope) / "events" / f"{uid}.jsonl"


# ---- a conversation with no folder: its own folder in the tool's home
def folderless_dir(uid: str, home: Path | None = None) -> Path:
    return (home or tool_home()) / "chat" / uid


def folderless_session(uid: str, home: Path | None = None) -> Path:
    return folderless_dir(uid, home) / "session.json"


def folderless_events(uid: str, home: Path | None = None) -> Path:
    return folderless_dir(uid, home) / "events.jsonl"


def folderless_usage(uid: str, home: Path | None = None) -> Path:
    return folderless_dir(uid, home) / "usage.jsonl"


# ---- the places older versions used (their files are moved to the new ones)
def legacy_session(project_path: str | Path, uid: str) -> Path:
    return project_dir(project_path) / "sessions" / f"{uid}.json"


def legacy_usage(project_path: str | Path, uid: str) -> Path:
    return project_dir(project_path) / "usage" / f"{uid}.jsonl"


def locate(project_path: str | Path, scratch: bool, scope: str, uid: str, home: Path | None = None) -> dict:
    """Where one conversation's files are: {"session": Path, "usage": Path, "base": the folder that holds them}. `scratch`: it has no folder."""
    if scratch:
        return {"session": folderless_session(uid, home), "usage": folderless_usage(uid, home), "base": folderless_dir(uid, home)}
    return {"session": session_file(project_path, scope, uid), "usage": usage_file(project_path, scope, uid), "base": project_dir(project_path)}


def every_place(project_path: str | Path | None, uid: str, home: Path | None = None) -> list[Path]:
    """All the places a conversation's session file may be (new, old and folderless): to find it, or to remove a copy that is out of date."""
    out = [folderless_session(uid, home)]
    if project_path:
        out += [session_file(project_path, s, uid) for s in SCOPES] + [legacy_session(project_path, uid)]
    return out
